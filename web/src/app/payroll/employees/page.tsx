'use client';

/** Employees for payroll: their salary with its history, allowances, deductions and advances. */
import { ReactNode, useCallback, useEffect, useState } from 'react';
import clsx from 'clsx';
import { PlusIcon, UserGroupIcon } from '@heroicons/react/24/outline';
import { FormPanel, FormSpec, Notice, PayrollPage, Values, useToast } from '@/components/payroll/parts';
import {
  ConfirmDialog, DetailSection, EmptyState, LoadingState, SlideOver, TableCard, Tabs, btnPrimary, btnSecondary, inputClass,
  tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { Advance, Employee, EmployeeFile, PAYROLL, PER, PayItem, Salary, monthName } from '@/lib/payroll';

interface Options { departments: { id: number; name: string }[]; users: { id: number; name: string }[] }

const PEOPLE = `${PAYROLL}employees/`;
const CONTRACT = [
  { value: 'PERMANENT', label: 'Permanent' }, { value: 'FIXED_TERM', label: 'Fixed term' }, { value: 'CASUAL', label: 'Casual' },
];
const METHOD = [
  { value: 'BANK', label: 'Bank transfer' }, { value: 'MOBILE', label: 'Mobile money' }, { value: 'CASH', label: 'Cash' },
];
const BASIS = [
  { value: 'MONTHLY', label: 'Per month' }, { value: 'DAILY', label: 'Per day worked' }, { value: 'HOURLY', label: 'Per hour worked' },
];
const KIND = { EARNING: 'Allowance', DEDUCTION: 'Deduction', ADJUSTMENT: 'Correction' };
const labelOf = (list: { value: string; label: string }[], value: string) => list.find((x) => x.value === value)?.label ?? value;
const money = (value: string | number) => formatMoney(value, 'TZS');
const pay = (s: Salary | null) => (s ? `${money(s.amount)} ${PER[s.basis]}` : '—');
const thisMonth = () => `${toLocalDateString().slice(0, 7)}-01`;
const months = (x: PayItem) => (
  !x.last_month ? `every month from ${monthName(x.first_month)}`
    : x.last_month === x.first_month ? monthName(x.first_month) : `${monthName(x.first_month)} to ${monthName(x.last_month)}`);

/** The panel fields of a person; `e` is missing for a new one. */
function personForm(options: Options, e?: Employee): Pick<FormSpec, 'sections' | 'initial'> {
  const choose = (list: { id: number; name: string }[], none: string) => [
    { value: '', label: none }, ...list.map((x) => ({ value: String(x.id), label: x.name }))];
  return {
    initial: {
      name: e?.name ?? '', number: e?.number ?? '', job_title: e?.job_title ?? '', department: String(e?.department ?? ''),
      user: String(e?.user ?? ''), contract: e?.contract ?? 'PERMANENT', start_date: e?.start_date ?? toLocalDateString(),
      end_date: e?.end_date ?? '', basis: 'MONTHLY', amount: '', pay_method: e?.pay_method ?? 'BANK', bank_name: e?.bank_name ?? '',
      bank_account: e?.bank_account ?? '', mobile_number: e?.mobile_number ?? '', tin: e?.tin ?? '', nssf_number: e?.nssf_number ?? '',
      in_pension: e?.in_pension ?? true, student_loan: e?.student_loan ?? false, student_loan_number: e?.student_loan_number ?? '',
      nonresident: e ? !e.is_resident : false, secondary_employment: e?.secondary_employment ?? false,
    },
    sections: [
      {
        title: 'Person',
        fields: [
          { name: 'name', label: 'Full name', required: true, max: 150 },
          { name: 'job_title', label: 'Job', max: 100 },
          { name: 'department', label: 'Department', type: 'select', options: choose(options.departments, 'No department') },
          { name: 'number', label: 'Staff number', max: 30, hint: e ? undefined : 'Leave empty to get the next number.' },
          {
            name: 'user', label: 'System account', type: 'select', options: choose(options.users, 'None'),
            hint: 'With an account and the permission "View own payslips", this person sees his or her own payslips.',
          },
        ],
      },
      {
        title: 'Employment',
        fields: [
          { name: 'contract', label: 'Contract', type: 'select', options: CONTRACT },
          { name: 'start_date', label: 'First day', type: 'date', required: true },
          { name: 'end_date', label: 'Last day', type: 'date', hint: 'Leave empty while he or she works here. The last month is paid for the days employed.' },
        ],
      },
      ...(e ? [] : [{
        title: 'Basic salary',
        fields: [
          { name: 'basis', label: 'Paid', type: 'select' as const, options: BASIS },
          { name: 'amount', label: 'Amount in TZS', type: 'amount' as const, required: true },
        ],
      }]),
      {
        title: 'Payment',
        fields: [
          { name: 'pay_method', label: 'Paid by', type: 'select', options: METHOD },
          { name: 'bank_name', label: 'Bank', max: 100, shown: (v) => v.pay_method === 'BANK' },
          { name: 'bank_account', label: 'Bank account', max: 40, shown: (v) => v.pay_method === 'BANK' },
          { name: 'mobile_number', label: 'Mobile money number', max: 20, shown: (v) => v.pay_method === 'MOBILE' },
        ],
      },
      {
        title: 'Tax and funds',
        fields: [
          { name: 'tin', label: 'TIN', max: 30 },
          { name: 'in_pension', label: 'Pays into the pension fund (NSSF)', type: 'check' },
          { name: 'nssf_number', label: 'NSSF number', max: 30, shown: (v) => Boolean(v.in_pension) },
          { name: 'student_loan', label: 'Has a HESLB student loan', type: 'check' },
          { name: 'student_loan_number', label: 'HESLB number', max: 40, shown: (v) => Boolean(v.student_loan) },
          { name: 'nonresident', label: 'Not a tax resident of Tanzania', type: 'check', hint: 'Taxed at one flat rate.' },
          {
            name: 'secondary_employment', label: 'This is a second employment', type: 'check',
            hint: 'The main employer already uses the tax bands, so the highest rate applies here.',
          },
        ],
      },
    ],
  };
}

function personBody({ basis: _b, amount: _a, nonresident, ...v }: Values) {
  return { ...v, department: v.department || null, user: v.user || null, end_date: v.end_date || null, is_resident: !nonresident };
}

/** A titled list with an optional "Add" button. */
function Block({ title, add, empty, children }: { title: string; add?: { label: string; run: () => void }; empty: string; children: ReactNode[] }) {
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{title}</p>
        {add && <button onClick={add.run} className="text-xs font-semibold text-brand-600 hover:text-brand-700">{add.label}</button>}
      </div>
      <div className="divide-y divide-slate-100 rounded-xl bg-slate-50 text-sm">
        {children.length ? children : <p className="px-4 py-2.5 text-xs text-slate-500">{empty}</p>}
      </div>
    </section>
  );
}

function Row({ main, sub, amount, children }: { main: ReactNode; sub: ReactNode; amount: ReactNode; children?: ReactNode }) {
  return (
    <div className="px-4 py-2.5">
      <div className="flex justify-between gap-4">
        <span className="min-w-0 break-words text-slate-700">{main}</span>
        <span className="whitespace-nowrap font-semibold text-slate-800">{amount}</span>
      </div>
      <p className="text-xs text-slate-500">{sub}</p>
      {children && <div className="mt-1 flex flex-wrap gap-4 text-xs font-semibold">{children}</div>}
    </div>
  );
}
const linkClass = 'text-brand-600 hover:text-brand-700';

export default function EmployeesPage() {
  const { can } = usePermissions();
  const edit = can('payroll.employees');
  const [rows, setRows] = useState<Employee[] | null>(null);
  const [options, setOptions] = useState<Options>({ departments: [], users: [] });
  const [error, setError] = useState('');
  const [tab, setTab] = useState<'active' | 'left'>('active');
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState<EmployeeFile | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [removing, setRemoving] = useState<{ title: string; message: string; url: string; person?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, show] = useToast();

  const load = useCallback(async () => {
    try {
      const [people, choices] = await Promise.all([
        api.get<Employee[]>(PEOPLE), edit ? api.get<Options>(`${PAYROLL}options/`) : null]);
      setRows(people.data);
      if (choices) setOptions(choices.data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, 'The employees could not be loaded.'));
    }
  }, [edit]);
  useEffect(() => { load(); }, [load]);

  const view = async (id: number) => {
    try {
      setOpen((await api.get<EmployeeFile>(`${PEOPLE}${id}/`)).data);
    } catch (err) {
      show(apiErrorMessage(err, 'The employee could not be loaded.'), false);
    }
  };
  /** After every change: the open person and the list again. */
  const saved = async (id: number, text: string) => {
    show(text);
    await Promise.all([view(id), load()]);
  };

  const addPerson = () => setForm({
    title: 'Add employee', saveLabel: 'Add employee', ...personForm(options),
    save: async (v) => {
      const { data } = await api.post(PEOPLE, { ...personBody(v), first_salary: { basis: v.basis, amount: v.amount } });
      await saved(data.id, 'Employee added');
    },
  });
  const editPerson = (e: EmployeeFile) => setForm({
    title: e.name, subtitle: 'Change details', ...personForm(options, e),
    save: async (v) => { await api.patch(`${PEOPLE}${e.id}/`, personBody(v)); await saved(e.id, 'Saved'); },
  });
  const changeSalary = (e: EmployeeFile) => setForm({
    title: 'Change salary', subtitle: e.name, saveLabel: 'Change salary',
    intro: <p className="text-sm text-slate-600">Now {pay(e.salary)}. The old salary stays in the history, and approved months do not change.</p>,
    sections: [{
      title: 'New salary',
      fields: [
        { name: 'basis', label: 'Paid', type: 'select', options: BASIS },
        { name: 'amount', label: 'Amount in TZS', type: 'amount', required: true },
        { name: 'valid_from', label: 'From', type: 'date', required: true, hint: 'In the middle of a month, both salaries count for their days.' },
        { name: 'reason', label: 'Reason', max: 200 },
      ],
    }],
    initial: { basis: e.salary?.basis ?? 'MONTHLY', amount: '', valid_from: thisMonth(), reason: '' },
    save: async (v) => { await api.post(`${PEOPLE}${e.id}/salary/`, v); await saved(e.id, 'Salary changed'); },
  });
  const itemForm = (e: EmployeeFile, item?: PayItem) => setForm({
    title: item ? 'Change' : 'Add allowance or deduction', subtitle: e.name,
    sections: [
      {
        title: 'What it is',
        fields: [
          {
            name: 'kind', label: 'Kind', type: 'select',
            options: [{ value: 'EARNING', label: 'Allowance or bonus' }, { value: 'DEDUCTION', label: 'Deduction' },
              { value: 'ADJUSTMENT', label: 'Correction of an earlier month' }],
          },
          { name: 'name', label: 'Name on the payslip', required: true, max: 100 },
          {
            name: 'amount', label: 'Amount in TZS', type: 'amount', required: true, negative: true,
            hint: 'Only a correction may be below zero (too much was paid before).',
          },
          { name: 'reason', label: 'Which month is corrected, and why', required: true, shown: (v) => v.kind === 'ADJUSTMENT' },
        ],
      },
      {
        title: 'When',
        fields: [
          { name: 'first_month', label: 'First month', type: 'month' },
          { name: 'last_month', label: 'Last month', type: 'month', empty: 'Every month until changed', shown: (v) => v.kind !== 'ADJUSTMENT',
            hint: 'For a single payment choose the same month twice.' },
        ],
      },
      {
        title: 'Tax and pension',
        fields: [
          { name: 'taxable', label: 'Taxed (PAYE)', type: 'check', shown: (v) => v.kind !== 'DEDUCTION' },
          { name: 'pensionable', label: 'Counts for the pension fund (NSSF)', type: 'check', shown: (v) => v.kind !== 'DEDUCTION',
            hint: 'Ask your accountant before you leave out one of these.' },
        ],
      },
    ],
    initial: {
      kind: item?.kind ?? 'EARNING', name: item?.name ?? '', amount: item ? String(Number(item.amount)) : '', reason: item?.reason ?? '',
      first_month: item?.first_month ?? thisMonth(), last_month: item?.last_month ?? '', taxable: item?.taxable ?? true,
      pensionable: item?.pensionable ?? true,
    },
    save: async (v) => {
      const body = { ...v, employee: e.id, last_month: v.last_month || null };
      await (item ? api.patch(`${PAYROLL}items/${item.id}/`, body) : api.post(`${PAYROLL}items/`, body));
      await saved(e.id, 'Saved');
    },
  });
  const addAdvance = (e: EmployeeFile) => setForm({
    title: 'Add salary advance or loan', subtitle: e.name,
    intro: <p className="text-sm text-slate-600">The instalment is taken from each pay run until nothing is left. This only records the advance; it does not pay it out.</p>,
    sections: [{
      title: 'Advance',
      fields: [
        { name: 'name', label: 'Name on the payslip', required: true, max: 100 },
        { name: 'amount', label: 'Amount given, in TZS', type: 'amount', required: true },
        { name: 'instalment', label: 'Taken back each month, in TZS', type: 'amount', required: true },
        { name: 'given_on', label: 'Given on', type: 'date', required: true },
        { name: 'first_month', label: 'First month to take back', type: 'month' },
      ],
    }],
    initial: { name: 'Salary advance', amount: '', instalment: '', given_on: toLocalDateString(), first_month: thisMonth() },
    save: async (v) => { await api.post(`${PAYROLL}advances/`, { ...v, employee: e.id }); await saved(e.id, 'Advance added'); },
  });
  const changeInstalment = (e: EmployeeFile, a: Advance) => setForm({
    title: 'Change instalment', subtitle: `${a.name} · ${money(a.balance)} left`,
    sections: [{ title: 'Instalment', fields: [{ name: 'instalment', label: 'Taken back each month, in TZS', type: 'amount', required: true }] }],
    initial: { instalment: String(Number(a.instalment)) },
    save: async (v) => { await api.patch(`${PAYROLL}advances/${a.id}/`, v); await saved(e.id, 'Instalment changed'); },
  });
  const repay = (e: EmployeeFile, a: Advance) => setForm({
    title: 'Record a repayment', subtitle: `${a.name} · ${money(a.balance)} left`,
    intro: <p className="text-sm text-slate-600">For money paid back by hand, or an amount you decide not to ask for any more.</p>,
    sections: [{
      title: 'Repayment',
      fields: [{ name: 'amount', label: 'Amount in TZS', type: 'amount', required: true }, { name: 'note', label: 'Note', required: true }],
    }],
    initial: { amount: '', note: '' },
    save: async (v) => { await api.post(`${PAYROLL}advances/${a.id}/repay/`, v); await saved(e.id, 'Repayment recorded'); },
  });

  const remove = async () => {
    if (!removing || !open || busy) return;
    setBusy(true);
    try {
      await api.delete(removing.url);
      if (removing.person) { setOpen(null); show('Employee deleted'); await load(); } else await saved(open.id, 'Deleted');
    } catch (err) {
      show(apiErrorMessage(err, 'This could not be deleted.'), false);
    } finally {
      setRemoving(null);
      setBusy(false);
    }
  };

  const closeView = useCallback(() => setOpen(null), []);
  const closeForm = useCallback(() => setForm(null), []);
  const wanted = search.trim().toLowerCase();
  const listed = (rows ?? []).filter((e) => e.is_active === (tab === 'active')
    && (!wanted || `${e.name} ${e.number} ${e.job_title} ${e.department_name}`.toLowerCase().includes(wanted)));
  const addButton = edit && <button onClick={addPerson} className={btnPrimary}><PlusIcon className="h-4 w-4" /> Add employee</button>;

  return (
    <PayrollPage title="Employees" subtitle="Everybody who is paid by the hotel, with or without a system account" toast={toast}
      actions={rows?.length ? addButton : undefined}>
      {error && <Notice tone="red">{error}</Notice>}
      {!rows && !error && <LoadingState />}
      {rows && rows.length === 0 && (
        <TableCard><EmptyState icon={UserGroupIcon} title="No employees yet." text="Add the people you pay every month." action={addButton} /></TableCard>
      )}
      {rows && rows.length > 0 && (
        <>
          <Tabs active={tab} onChange={setTab} tabs={[
            { key: 'active', label: 'Working here', count: rows.filter((e) => e.is_active).length },
            { key: 'left', label: 'Left', count: rows.filter((e) => !e.is_active).length },
          ]} />
          <input aria-label="Search employees" placeholder="Search by name, number, job or department" value={search}
            onChange={(e) => setSearch(e.target.value)} className={clsx(inputClass, 'max-w-md')} />
          <TableCard>
            {listed.length === 0 ? <EmptyState icon={UserGroupIcon} title="Nobody found." /> : (
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Name</th>
                    <th className={clsx(thClass, 'max-sm:hidden')}>Job</th>
                    <th className={clsx(thClass, 'max-md:hidden')}>Department</th>
                    <th className={clsx(thClass, 'max-md:hidden')}>{tab === 'active' ? 'Since' : 'Last day'}</th>
                    <th className={clsx(thClass, 'text-right')}>Basic salary</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {listed.map((e) => (
                    <tr key={e.id} className={trClass}>
                      <td className={tdClass}>
                        <button onClick={() => view(e.id)} className="text-left font-semibold text-brand-600 hover:text-brand-700">{e.name}</button>
                        <p className="text-xs text-slate-400">{e.number}</p>
                      </td>
                      <td className={clsx(tdClass, 'max-sm:hidden')}>{e.job_title || '—'}</td>
                      <td className={clsx(tdClass, 'max-md:hidden')}>{e.department_name || '—'}</td>
                      <td className={clsx(tdClass, 'whitespace-nowrap max-md:hidden')}>{tab === 'active' ? e.start_date : e.end_date}</td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <span className="whitespace-nowrap font-semibold">{e.salary ? money(e.salary.amount) : '—'}</span>
                        {e.salary && <p className="text-xs text-slate-400">{PER[e.salary.basis]}</p>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </TableCard>
        </>
      )}

      <SlideOver open={!!open && !form} onClose={closeView} icon={UserGroupIcon} wide title={open?.name ?? ''}
        subtitle={[open?.job_title, open?.department_name].filter(Boolean).join(' · ') || undefined}
        footer={open && edit && (
          <>
            <button className={clsx(btnSecondary, '!text-red-600')} onClick={() => setRemoving({
              person: true, url: `${PEOPLE}${open.id}/`, title: `Delete ${open.name}?`,
              message: 'Only for somebody added by mistake. For somebody who leaves, enter the last day instead.',
            })}>Delete</button>
            <button className={btnPrimary} onClick={() => editPerson(open)}>Change details</button>
          </>
        )}>
        {open && (
          <>
            <Block title="Basic salary" empty="No salary yet." add={edit ? { label: 'Change salary', run: () => changeSalary(open) } : undefined}>
              {open.salaries.map((s) => (
                <Row key={s.id} main={`From ${s.valid_from}`} amount={pay(s)}
                  sub={[s.reason, s.by_name && `entered by ${s.by_name}`].filter(Boolean).join(' · ')} />
              ))}
            </Block>
            <Block title="Allowances and deductions" empty="None." add={edit ? { label: 'Add', run: () => itemForm(open) } : undefined}>
              {open.items.map((x) => (
                <Row key={x.id} main={x.name} amount={`${x.kind === 'DEDUCTION' ? '-' : ''}${money(x.amount)}`}
                  sub={[KIND[x.kind], months(x), x.kind !== 'DEDUCTION' && !x.taxable && 'not taxed',
                    x.kind !== 'DEDUCTION' && !x.pensionable && 'not for NSSF', x.reason].filter(Boolean).join(' · ')}>
                  {edit && <>
                    <button className={linkClass} onClick={() => itemForm(open, x)}>Change</button>
                    <button className="text-red-600" onClick={() => setRemoving({
                      url: `${PAYROLL}items/${x.id}/`, title: `Delete ${x.name}?`, message: 'Approved months keep it; later ones no longer have it.',
                    })}>Delete</button>
                  </>}
                </Row>
              ))}
            </Block>
            <Block title="Salary advances and loans" empty="None." add={edit ? { label: 'Add', run: () => addAdvance(open) } : undefined}>
              {open.loans.map((a) => (
                <Row key={a.id} main={a.name} amount={`${money(a.balance)} left`}
                  sub={<>
                    {money(a.amount)} given on {a.given_on}, {money(a.instalment)} back each month from {monthName(a.first_month)}
                    {a.repayments.map((r, i) => <span key={i} className="block">{r.month || r.note}: {money(r.amount)} back</span>)}
                  </>}>
                  {edit && Number(a.balance) > 0 && <>
                    <button className={linkClass} onClick={() => changeInstalment(open, a)}>Change instalment</button>
                    <button className={linkClass} onClick={() => repay(open, a)}>Record a repayment</button>
                  </>}
                  {edit && a.repayments.length === 0 && (
                    <button className="text-red-600" onClick={() => setRemoving({
                      url: `${PAYROLL}advances/${a.id}/`, title: `Delete ${a.name}?`, message: 'Only for an advance entered by mistake.',
                    })}>Delete</button>
                  )}
                </Row>
              ))}
            </Block>
            <DetailSection title="Employment" rows={[
              ['Staff number', open.number], ['Contract', labelOf(CONTRACT, open.contract)], ['First day', open.start_date],
              ['Last day', open.end_date], ['System account', open.user_email],
            ]} />
            <DetailSection title="Payment" rows={[
              ['Paid by', labelOf(METHOD, open.pay_method)],
              ...(open.pay_method === 'BANK' ? [['Bank', open.bank_name], ['Bank account', open.bank_account]] as [string, string][] : []),
              ...(open.pay_method === 'MOBILE' ? [['Mobile money number', open.mobile_number]] as [string, string][] : []),
            ]} />
            <DetailSection title="Tax and funds" rows={[
              ['TIN', open.tin], ['NSSF number', open.in_pension ? open.nssf_number : 'Does not pay into NSSF'],
              ['HESLB student loan', open.student_loan ? open.student_loan_number || 'Yes' : 'No'],
              ['Tax resident', open.is_resident ? 'Yes' : 'No'], ['Second employment', open.secondary_employment ? 'Yes' : 'No'],
            ]} />
          </>
        )}
      </SlideOver>
      {form && <FormPanel spec={form} onClose={closeForm} />}
      <ConfirmDialog open={!!removing} title={removing?.title ?? ''} message={removing?.message} busy={busy}
        onConfirm={remove} onCancel={() => setRemoving(null)} />
    </PayrollPage>
  );
}
