'use client';

/** Employees for payroll: their salary with its history, allowances, deductions and advances. */
import { ReactNode, useCallback, useEffect, useState } from 'react';
import clsx from 'clsx';
import { PlusIcon, UserGroupIcon } from '@heroicons/react/24/outline';
import { Field, FormPanel, FormSpec, Notice, PayrollPage, Values, useToast } from '@/components/payroll/parts';
import {
  ConfirmDialog, DetailSection, EmptyState, LoadingState, SlideOver, TableCard, Tabs, btnPrimary, btnSecondary, inputClass,
  tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { sendOnce } from '@/lib/requestKey';
import { msg, t } from '@/lib/i18n';
import { parseLocalDate, showDate, toLocalDateString } from '@/lib/dates';
import { currencyChoices, formatMoney, hasDecimals } from '@/lib/format';
import { Advance, Employee, EmployeeFile, PAYROLL, PER, PayItem, Salary, monthName } from '@/lib/payroll';

interface Options { departments: { id: number; name: string }[]; users: { id: number; name: string }[] }

const PEOPLE = `${PAYROLL}employees/`;
const CONTRACT = [
  { value: 'PERMANENT', label: msg('Permanent') }, { value: 'FIXED_TERM', label: msg('Fixed term') }, { value: 'CASUAL', label: msg('Casual') },
];
const METHOD = [
  { value: 'BANK', label: msg('Bank transfer') }, { value: 'MOBILE', label: msg('Mobile money') }, { value: 'CASH', label: msg('Cash') },
];
const BASIS = [
  { value: 'MONTHLY', label: msg('Per month') }, { value: 'DAILY', label: msg('Per day worked') }, { value: 'HOURLY', label: msg('Per hour worked') },
];
const KIND = { EARNING: msg('Allowance'), DEDUCTION: msg('Deduction'), ADJUSTMENT: msg('Correction') };
const labelOf = (list: { value: string; label: string }[], value: string) => t(list.find((x) => x.value === value)?.label ?? value);
const money = (value: string | number, currency = 'TZS') => formatMoney(value, currency);
/** The currency something is agreed in, and the amount: with cents where the currency has them. */
const agreed = (now?: string, more: Partial<Field> = {}): Field[] => [
  {
    name: 'currency', label: t('Agreed in'), type: 'select', options: currencyChoices(now).map((c) => ({ value: c, label: c })),
    hint: t('Tax and pay are always counted in TZS. For another currency, each pay run asks for the exchange rate of its month.'),
  },
  { name: 'amount', label: t('Amount'), type: 'amount', required: true, step: (v) => (hasDecimals(String(v.currency)) ? '0.01' : '1'), ...more },
];
const pay = (s: Salary | null) => (s ? `${money(s.amount, s.currency)} ${t(PER[s.basis])}` : '—');
const day = (value: string | null) => (value ? showDate(parseLocalDate(value)) : '');
const thisMonth = () => `${toLocalDateString().slice(0, 7)}-01`;
const months = (x: PayItem) => (
  !x.last_month ? t('every month from {month}', { month: monthName(x.first_month) })
    : x.last_month === x.first_month ? monthName(x.first_month) : t('{start} to {end}', { start: monthName(x.first_month), end: monthName(x.last_month) }));

/** The panel fields of a person; `e` is missing for a new one. */
function personForm(options: Options, e?: Employee): Pick<FormSpec, 'sections' | 'initial'> {
  const choose = (list: { id: number; name: string }[], none: string) => [
    { value: '', label: none }, ...list.map((x) => ({ value: String(x.id), label: x.name }))];
  return {
    initial: {
      name: e?.name ?? '', number: e?.number ?? '', job_title: e?.job_title ?? '', department: String(e?.department ?? ''),
      user: String(e?.user ?? ''), contract: e?.contract ?? 'PERMANENT', start_date: e?.start_date ?? toLocalDateString(),
      end_date: e?.end_date ?? '', basis: 'MONTHLY', currency: 'TZS', amount: '', pay_method: e?.pay_method ?? 'BANK', bank_name: e?.bank_name ?? '',
      bank_account: e?.bank_account ?? '', mobile_number: e?.mobile_number ?? '', tin: e?.tin ?? '', nssf_number: e?.nssf_number ?? '',
      in_pension: e?.in_pension ?? true, student_loan: e?.student_loan ?? false, student_loan_number: e?.student_loan_number ?? '',
      nonresident: e ? !e.is_resident : false, secondary_employment: e?.secondary_employment ?? false,
    },
    sections: [
      {
        title: t('Person'),
        fields: [
          { name: 'name', label: t('Full name'), required: true, max: 150 },
          { name: 'job_title', label: t('Job'), max: 100 },
          { name: 'department', label: t('Department'), type: 'select', options: choose(options.departments, t('No department')) },
          { name: 'number', label: t('Staff number'), max: 30, hint: e ? undefined : t('Leave empty to get the next number.') },
          {
            name: 'user', label: t('System account'), type: 'select', options: choose(options.users, t('None')),
            hint: t('With an account and the permission "See own payslips", this person sees his or her own payslips.'),
          },
        ],
      },
      {
        title: t('Employment'),
        fields: [
          { name: 'contract', label: t('Contract'), type: 'select', options: CONTRACT },
          { name: 'start_date', label: t('First day'), type: 'date', required: true },
          { name: 'end_date', label: t('Last day'), type: 'date', hint: t('Leave empty while he or she works here. The last month is paid for the days employed.') },
        ],
      },
      ...(e ? [] : [{
        title: t('Basic salary'),
        fields: [
          { name: 'basis', label: t('Paid'), type: 'select' as const, options: BASIS },
          ...agreed(),
        ],
      }]),
      {
        title: t('Payment'),
        fields: [
          { name: 'pay_method', label: t('Paid by'), type: 'select', options: METHOD },
          { name: 'bank_name', label: t('Bank'), max: 100, shown: (v) => v.pay_method === 'BANK' },
          { name: 'bank_account', label: t('Bank account'), max: 40, shown: (v) => v.pay_method === 'BANK' },
          { name: 'mobile_number', label: t('Mobile money number'), max: 20, shown: (v) => v.pay_method === 'MOBILE' },
        ],
      },
      {
        title: t('Tax and funds'),
        fields: [
          { name: 'tin', label: t('TIN'), max: 30 },
          { name: 'in_pension', label: t('Pays into the pension fund (NSSF)'), type: 'check' },
          { name: 'nssf_number', label: t('NSSF number'), max: 30, shown: (v) => Boolean(v.in_pension) },
          { name: 'student_loan', label: t('Has a HESLB student loan'), type: 'check' },
          { name: 'student_loan_number', label: t('HESLB number'), max: 40, shown: (v) => Boolean(v.student_loan) },
          { name: 'nonresident', label: t('Not a tax resident of Tanzania'), type: 'check', hint: t('Taxed at one flat rate.') },
          {
            name: 'secondary_employment', label: t('This is a second employment'), type: 'check',
            hint: t('The main employer already uses the tax bands, so the highest rate applies here.'),
          },
        ],
      },
    ],
  };
}

function personBody({ basis: _b, currency: _c, amount: _a, nonresident, ...v }: Values) {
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
      setError(apiErrorMessage(err, t('The employees could not be loaded.')));
    }
  }, [edit]);
  useEffect(() => { load(); }, [load]);

  const view = async (id: number) => {
    try {
      setOpen((await api.get<EmployeeFile>(`${PEOPLE}${id}/`)).data);
    } catch (err) {
      show(apiErrorMessage(err, t('The employee could not be loaded.')), false);
    }
  };
  /** After every change: the open person and the list again. */
  const saved = async (id: number, text: string) => {
    show(text);
    await Promise.all([view(id), load()]);
  };

  const addPerson = () => setForm({
    title: t('Add employee'), saveLabel: t('Add employee'), ...personForm(options),
    save: async (v, confirmed) => {
      const { data } = await api.post(PEOPLE, {
        ...personBody(v), first_salary: { basis: v.basis, currency: v.currency, amount: v.amount }, ...(confirmed ? { confirm: true } : {}),
      });
      await saved(data.id, t('Employee added'));
    },
  });
  const editPerson = (e: EmployeeFile) => setForm({
    title: e.name, subtitle: t('Change details'), ...personForm(options, e),
    save: async (v, confirmed) => {
      await api.patch(`${PEOPLE}${e.id}/`, { ...personBody(v), ...(confirmed ? { confirm: true } : {}) });
      await saved(e.id, t('Saved'));
    },
  });
  const changeSalary = (e: EmployeeFile) => setForm({
    title: t('Change salary'), subtitle: e.name, saveLabel: t('Change salary'),
    intro: <p className="text-sm text-slate-600">{t('Now {salary}. The old salary stays in the history, and approved months do not change.', { salary: pay(e.salary) })}</p>,
    sections: [{
      title: t('New salary'),
      fields: [
        { name: 'basis', label: t('Paid'), type: 'select', options: BASIS },
        ...agreed(e.salary?.currency),
        { name: 'valid_from', label: t('From'), type: 'date', required: true, hint: t('In the middle of a month, both salaries count for their days.') },
        { name: 'reason', label: t('Reason'), max: 200 },
      ],
    }],
    initial: { basis: e.salary?.basis ?? 'MONTHLY', currency: e.salary?.currency ?? 'TZS', amount: '', valid_from: thisMonth(), reason: '' },
    save: async (v) => { await api.post(`${PEOPLE}${e.id}/salary/`, v); await saved(e.id, t('Salary changed')); },
  });
  const itemForm = (e: EmployeeFile, item?: PayItem) => setForm({
    title: item ? t('Change') : t('Add allowance or deduction'), subtitle: e.name,
    sections: [
      {
        title: t('What it is'),
        fields: [
          {
            name: 'kind', label: t('Kind'), type: 'select',
            options: [{ value: 'EARNING', label: t('Allowance or bonus') }, { value: 'DEDUCTION', label: t('Deduction') },
              { value: 'ADJUSTMENT', label: t('Correction of an earlier month') }],
          },
          { name: 'name', label: t('Name on the payslip'), required: true, max: 100 },
          ...agreed(item?.currency, { negative: true, hint: t('Only a correction may be below zero (too much was paid before).') }),
          { name: 'reason', label: t('Which month is corrected, and why'), required: true, shown: (v) => v.kind === 'ADJUSTMENT' },
        ],
      },
      {
        title: t('When'),
        fields: [
          { name: 'first_month', label: t('First month'), type: 'month' },
          { name: 'last_month', label: t('Last month'), type: 'month', empty: t('Every month until changed'), shown: (v) => v.kind !== 'ADJUSTMENT',
            hint: t('For a single payment choose the same month twice.') },
        ],
      },
      {
        title: t('Tax and pension'),
        fields: [
          { name: 'taxable', label: t('Taxed (PAYE)'), type: 'check', shown: (v) => v.kind !== 'DEDUCTION' },
          { name: 'pensionable', label: t('Counts for the pension fund (NSSF)'), type: 'check', shown: (v) => v.kind !== 'DEDUCTION',
            hint: t('Ask your accountant before you leave out one of these.') },
        ],
      },
    ],
    initial: {
      kind: item?.kind ?? 'EARNING', name: item?.name ?? '', currency: item?.currency ?? 'TZS', amount: item ? String(Number(item.amount)) : '', reason: item?.reason ?? '',
      first_month: item?.first_month ?? thisMonth(), last_month: item?.last_month ?? '', taxable: item?.taxable ?? true,
      pensionable: item?.pensionable ?? true,
    },
    save: async (v) => {
      const body = { ...v, employee: e.id, last_month: v.last_month || null };
      await (item ? api.patch(`${PAYROLL}items/${item.id}/`, body) : api.post(`${PAYROLL}items/`, body));
      await saved(e.id, t('Saved'));
    },
  });
  const addAdvance = (e: EmployeeFile) => setForm({
    title: t('Add salary advance or loan'), subtitle: e.name,
    intro: <p className="text-sm text-slate-600">{t('The instalment is taken from each pay run until nothing is left. This only records the advance; it does not pay it out.')}</p>,
    sections: [{
      title: t('Advance'),
      fields: [
        { name: 'name', label: t('Name on the payslip'), required: true, max: 100 },
        { name: 'amount', label: t('Amount given, in TZS'), type: 'amount', required: true },
        { name: 'instalment', label: t('Taken back each month, in TZS'), type: 'amount', required: true },
        { name: 'given_on', label: t('Given on'), type: 'date', required: true },
        { name: 'first_month', label: t('First month to take back'), type: 'month' },
      ],
    }],
    initial: { name: t('Salary advance'), amount: '', instalment: '', given_on: toLocalDateString(), first_month: thisMonth() },
    once: true, save: async (v) => {
      const { data } = await sendOnce(`advance:${e.id}`, (key) =>
        api.post(`${PAYROLL}advances/`, { ...v, employee: e.id, idempotency_key: key }));
      await saved(e.id, data?.replayed ? t('This advance was already saved.') : t('Advance added'));
    },
  });
  const changeInstalment = (e: EmployeeFile, a: Advance) => setForm({
    title: t('Change instalment'), subtitle: `${a.name} · ${t('{amount} left', { amount: money(a.balance) })}`,
    sections: [{ title: t('Instalment'), fields: [{ name: 'instalment', label: t('Taken back each month, in TZS'), type: 'amount', required: true }] }],
    initial: { instalment: String(Number(a.instalment)) },
    save: async (v) => { await api.patch(`${PAYROLL}advances/${a.id}/`, v); await saved(e.id, t('Instalment changed')); },
  });
  const repay = (e: EmployeeFile, a: Advance) => setForm({
    title: t('Record a repayment'), subtitle: `${a.name} · ${t('{amount} left', { amount: money(a.balance) })}`,
    intro: <p className="text-sm text-slate-600">{t('For money paid back by hand, or an amount you decide not to ask for any more.')}</p>,
    sections: [{
      title: t('Repayment'),
      fields: [{ name: 'amount', label: t('Amount in TZS'), type: 'amount', required: true }, { name: 'note', label: t('Note'), required: true }],
    }],
    initial: { amount: '', note: '' },
    once: true, save: async (v) => {
      const { data } = await sendOnce(`repay:${a.id}`, (key) =>
        api.post(`${PAYROLL}advances/${a.id}/repay/`, { ...v, idempotency_key: key }));
      await saved(e.id, data?.replayed ? t('This repayment was already recorded.') : t('Repayment recorded'));
    },
  });

  const remove = async () => {
    if (!removing || !open || busy) return;
    setBusy(true);
    try {
      await api.delete(removing.url);
      if (removing.person) { setOpen(null); show(t('Employee deleted')); await load(); } else await saved(open.id, t('Deleted'));
    } catch (err) {
      show(apiErrorMessage(err, t('This could not be deleted.')), false);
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
  const addButton = edit && <button onClick={addPerson} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('Add employee')}</button>;

  return (
    <PayrollPage title={t('Employees')} subtitle={t('Everybody who is paid by the hotel, with or without a system account')} toast={toast}
      actions={rows?.length ? addButton : undefined}>
      {error && <Notice tone="red">{error}</Notice>}
      {!rows && !error && <LoadingState />}
      {rows && rows.length === 0 && (
        <TableCard><EmptyState icon={UserGroupIcon} title={t('No employees yet.')} text={t('Add the people you pay every month.')} action={addButton} /></TableCard>
      )}
      {rows && rows.length > 0 && (
        <>
          <Tabs active={tab} onChange={setTab} tabs={[
            { key: 'active', label: t('Working here'), count: rows.filter((e) => e.is_active).length },
            { key: 'left', label: t('Left'), count: rows.filter((e) => !e.is_active).length },
          ]} />
          <input aria-label={t('Search employees')} placeholder={t('Search by name, number, job or department')} value={search}
            onChange={(e) => setSearch(e.target.value)} className={clsx(inputClass, 'max-w-md')} />
          <TableCard>
            {listed.length === 0 ? <EmptyState icon={UserGroupIcon} title={t('Nobody found.')} /> : (
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Name')}</th>
                    <th className={clsx(thClass, 'max-sm:hidden')}>{t('Job')}</th>
                    <th className={clsx(thClass, 'max-md:hidden')}>{t('Department')}</th>
                    <th className={clsx(thClass, 'max-md:hidden')}>{tab === 'active' ? t('Since') : t('Last day')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Basic salary')}</th>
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
                      <td className={clsx(tdClass, 'whitespace-nowrap max-md:hidden')}>{tab === 'active' ? day(e.start_date) : day(e.end_date)}</td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <span className="whitespace-nowrap font-semibold">{e.salary ? money(e.salary.amount, e.salary.currency) : '—'}</span>
                        {e.salary && <p className="text-xs text-slate-400">{t(PER[e.salary.basis])}</p>}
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
              person: true, url: `${PEOPLE}${open.id}/`, title: t('Delete {name}?', { name: open.name }),
              message: t('Only for somebody added by mistake. For somebody who leaves, enter the last day instead.'),
            })}>{t('Delete')}</button>
            <button className={btnPrimary} onClick={() => editPerson(open)}>{t('Change details')}</button>
          </>
        )}>
        {open && (
          <>
            <Block title={t('Basic salary')} empty={t('No salary yet.')} add={edit ? { label: t('Change salary'), run: () => changeSalary(open) } : undefined}>
              {open.salaries.map((s) => (
                <Row key={s.id} main={t('From {date}', { date: day(s.valid_from) })} amount={pay(s)}
                  sub={[s.reason, s.by_name && t('entered by {name}', { name: s.by_name })].filter(Boolean).join(' · ')} />
              ))}
            </Block>
            <Block title={t('Allowances and deductions')} empty={t('None.')} add={edit ? { label: t('Add'), run: () => itemForm(open) } : undefined}>
              {open.items.map((x) => (
                <Row key={x.id} main={x.name} amount={`${x.kind === 'DEDUCTION' ? '-' : ''}${money(x.amount, x.currency)}`}
                  sub={[t(KIND[x.kind]), months(x), x.kind !== 'DEDUCTION' && !x.taxable && t('not taxed'),
                    x.kind !== 'DEDUCTION' && !x.pensionable && t('not for NSSF'), x.reason].filter(Boolean).join(' · ')}>
                  {edit && <>
                    <button className={linkClass} onClick={() => itemForm(open, x)}>{t('Change')}</button>
                    <button className="text-red-600" onClick={() => setRemoving({
                      url: `${PAYROLL}items/${x.id}/`, title: t('Delete {name}?', { name: x.name }), message: t('Approved months keep it; later ones no longer have it.'),
                    })}>{t('Delete')}</button>
                  </>}
                </Row>
              ))}
            </Block>
            <Block title={t('Salary advances and loans')} empty={t('None.')} add={edit ? { label: t('Add'), run: () => addAdvance(open) } : undefined}>
              {open.loans.map((a) => (
                <Row key={a.id} main={a.name} amount={t('{amount} left', { amount: money(a.balance) })}
                  sub={<>
                    {t('{amount} given on {date}, {instalment} back each month from {month}', {
                      amount: money(a.amount), date: day(a.given_on), instalment: money(a.instalment), month: monthName(a.first_month),
                    })}
                    {a.repayments.map((r, i) => <span key={i} className="block">{t('{what}: {amount} back', { what: r.month ? monthName(r.month) : r.note, amount: money(r.amount) })}</span>)}
                  </>}>
                  {edit && Number(a.balance) > 0 && <>
                    <button className={linkClass} onClick={() => changeInstalment(open, a)}>{t('Change instalment')}</button>
                    <button className={linkClass} onClick={() => repay(open, a)}>{t('Record a repayment')}</button>
                  </>}
                  {edit && a.repayments.length === 0 && (
                    <button className="text-red-600" onClick={() => setRemoving({
                      url: `${PAYROLL}advances/${a.id}/`, title: t('Delete {name}?', { name: a.name }), message: t('Only for an advance entered by mistake.'),
                    })}>{t('Delete')}</button>
                  )}
                </Row>
              ))}
            </Block>
            <DetailSection title={t('Employment')} rows={[
              [t('Staff number'), open.number], [t('Contract'), labelOf(CONTRACT, open.contract)], [t('First day'), day(open.start_date)],
              [t('Last day'), day(open.end_date)], [t('System account'), open.user_email],
            ]} />
            <DetailSection title={t('Payment')} rows={[
              [t('Paid by'), labelOf(METHOD, open.pay_method)],
              ...(open.pay_method === 'BANK' ? [[t('Bank'), open.bank_name], [t('Bank account'), open.bank_account]] as [string, string][] : []),
              ...(open.pay_method === 'MOBILE' ? [[t('Mobile money number'), open.mobile_number]] as [string, string][] : []),
            ]} />
            <DetailSection title={t('Tax and funds')} rows={[
              [t('TIN'), open.tin], [t('NSSF number'), open.in_pension ? open.nssf_number : t('Does not pay into NSSF')],
              [t('HESLB student loan'), open.student_loan ? open.student_loan_number || t('Yes') : t('No')],
              [t('Tax resident'), open.is_resident ? t('Yes') : t('No')], [t('Second employment'), open.secondary_employment ? t('Yes') : t('No')],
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
