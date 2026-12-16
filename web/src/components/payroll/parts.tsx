'use client';

/** Shared pieces of the payroll pages: the page frame with its menu, notices and one form panel. */
import { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';
import { BanknotesIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  FormSection, PageBody, PageHeader, SlideOver, SlideOverActions, Toast, inputClass, labelClass,
} from '@/components/ui';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { sendError } from '@/lib/requestKey';
import { msg, t } from '@/lib/i18n';
import { MONTHS, RunStatus } from '@/lib/payroll';

const MENU = [
  { label: msg('Pay runs'), href: '/payroll' },
  { label: msg('Employees'), href: '/payroll/employees' },
  { label: msg('Tax rates'), href: '/payroll/rates' },
  { label: msg('Reports'), href: '/payroll/reports' },
];

export type ToastState = { msg: string; ok: boolean } | null;

export function useToast() {
  const [toast, setToast] = useState<ToastState>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(timer.current), []);
  const show = useCallback((msg: string, ok = true) => {
    setToast({ msg, ok });
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setToast(null), 5000);
  }, []);
  return [toast, show] as const;
}

export function PayrollPage({ title, subtitle, actions, toast, children }: {
  title: string; subtitle: ReactNode; actions?: ReactNode; toast?: ToastState; children: ReactNode;
}) {
  const path = usePathname();
  return (
    <Layout title={title}>
      <PageBody>
        <Toast toast={toast ?? null} />
        <PageHeader icon={BanknotesIcon} title={title} subtitle={subtitle} actions={actions}
          crumbs={path === '/payroll' ? undefined : [{ label: t('Payroll'), href: '/payroll' }]} />
        <div className="overflow-x-auto border-b border-gray-200">
          <nav className="-mb-px flex gap-4 sm:gap-6">
            {MENU.map((m) => {
              const active = path === m.href || (m.href === '/payroll' && path.startsWith('/payroll/runs'));
              return (
                <Link key={m.href} href={m.href} className={clsx(
                  'whitespace-nowrap border-b-2 px-1 py-3 text-sm font-medium transition-colors',
                  active ? 'border-brand-600 text-brand-600' : 'border-transparent text-slate-500 hover:border-slate-300 hover:text-slate-700',
                )}>{t(m.label)}</Link>
              );
            })}
          </nav>
        </div>
        {children}
      </PageBody>
    </Layout>
  );
}

export function Notice({ tone = 'amber', children }: { tone?: 'amber' | 'red' | 'slate'; children: ReactNode }) {
  return (
    <div className={clsx('rounded-xl border px-4 py-3 text-sm', {
      amber: 'border-amber-200 bg-amber-50 text-amber-900',
      red: 'border-red-200 bg-red-50 text-red-700',
      slate: 'border-slate-200 bg-white text-slate-600',
    }[tone])}>{children}</div>
  );
}

const STATUS: Record<RunStatus, [string, string]> = {
  DRAFT: [msg('Draft'), 'bg-slate-100 text-slate-600'],
  CALCULATED: [msg('Calculated'), 'bg-blue-100 text-blue-700'],
  APPROVED: [msg('Approved'), 'bg-violet-100 text-violet-700'],
  PAID: [msg('Paid'), 'bg-emerald-100 text-emerald-700'],
};

export function StatusBadge({ status }: { status: RunStatus }) {
  return <span className={clsx('inline-block rounded-full px-2.5 py-1 text-xs font-semibold', STATUS[status][1])}>{t(STATUS[status][0])}</span>;
}

/** Month and year as two lists: every browser has them. value "2026-11-01" or "". */
export function MonthSelect({ id, value, onChange, empty }: {
  id: string; value: string; onChange: (value: string) => void;
  /** Text of the choice "no month"; without it a month is always chosen. */
  empty?: string;
}) {
  const year = Number(value.slice(0, 4)) || new Date().getFullYear();
  const month = value ? Number(value.slice(5, 7)) : 0;
  const now = new Date().getFullYear();
  const first = Math.min(year, now - 3);
  const years = Array.from({ length: Math.max(year, now + 2) - first + 1 }, (_, i) => first + i);
  const set = (y: number, m: number) => onChange(m ? `${y}-${String(m).padStart(2, '0')}-01` : '');
  return (
    <div className="flex gap-2">
      <select id={id} value={month} onChange={(e) => set(year, Number(e.target.value))} className={inputClass}>
        {empty !== undefined && <option value={0}>{empty}</option>}
        {MONTHS.map((m, i) => <option key={m} value={i + 1}>{t(m)}</option>)}
      </select>
      {month > 0 && (
        <select aria-label={t('Year')} value={year} onChange={(e) => set(Number(e.target.value), month)} className={clsx(inputClass, '!w-28')}>
          {years.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
      )}
    </div>
  );
}

export type Values = Record<string, string | boolean>;
export interface Field {
  name: string;
  label: string;
  type?: 'text' | 'amount' | 'number' | 'date' | 'month' | 'select' | 'check';
  options?: { value: string; label: string }[];
  required?: boolean;
  hint?: string;
  /** Text of "no month" for a month that may stay open. */
  empty?: string;
  step?: string | ((values: Values) => string);
  max?: number;
  negative?: boolean;
  shown?: (values: Values) => boolean;
}
export interface FormSpec {
  title: string;
  subtitle?: string;
  saveLabel?: string;
  intro?: ReactNode;
  sections: { title: string; fields: Field[] }[];
  initial: Values;
  /** Saves; what it throws is shown in the panel, which then stays open. */
  save: (values: Values, confirmed: boolean) => Promise<void>;
  /** `save` uses `sendOnce`: when no answer came, say that pressing again is safe. */
  once?: boolean;
}

/** One panel for every payroll form. Give it a new `key` for each form that is opened. */
export function FormPanel({ spec, onClose }: { spec: FormSpec; onClose: () => void }) {
  const [values, setValues] = useState<Values>(spec.initial);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  // What the server wants the person to have read before it saves
  const [warning, setWarning] = useState('');
  const notes = useRef<HTMLDivElement>(null);
  // The form is long: what there is to read must be seen next to the button just pressed
  useEffect(() => { if (error || warning) notes.current?.scrollIntoView?.({ block: 'center' }); }, [error, warning]);
  const busy = useRef(false);
  const set = (name: string, value: string | boolean) => {
    setWarning('');
    setValues((v) => ({ ...v, [name]: value }));
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError('');
    try {
      await spec.save(values, !!warning);
      onClose();
    } catch (err: any) {
      if (err?.response?.data?.code === 'approved_month') setWarning(apiErrorMessage(err));
      else setError((spec.once ? sendError : apiErrorMessage)(err, t('This could not be saved.')));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  const control = (f: Field) => {
    const id = `pay-${f.name}`;
    const value = String(values[f.name] ?? '');
    if (f.type === 'select') {
      return (
        <select id={id} value={value} required={f.required} onChange={(e) => set(f.name, e.target.value)} className={inputClass}>
          {f.options?.map((o) => <option key={o.value} value={o.value}>{t(o.label)}</option>)}
        </select>
      );
    }
    if (f.type === 'month') return <MonthSelect id={id} value={value} onChange={(v) => set(f.name, v)} empty={f.empty} />;
    const number = f.type === 'amount' || f.type === 'number';
    return (
      <input id={id} value={value} required={f.required} maxLength={number ? undefined : f.max ?? 200}
        type={number ? 'number' : f.type ?? 'text'} inputMode={number ? 'decimal' : undefined}
        min={number && !f.negative ? 0 : undefined} max={number ? f.max : undefined}
        step={number ? (typeof f.step === 'function' ? f.step(values) : f.step) ?? (f.type === 'amount' ? '1' : '0.01') : undefined}
        onChange={(e) => set(f.name, e.target.value)} className={inputClass} />
    );
  };

  return (
    <SlideOver open onClose={onClose} icon={BanknotesIcon} title={spec.title} subtitle={spec.subtitle} onSubmit={submit}
      footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={warning ? t('Save anyway') : spec.saveLabel ?? t('Save')} />}>
      {spec.intro}
      {spec.sections.map((s) => (
        <FormSection key={s.title} title={s.title}>
          {s.fields.filter((f) => !f.shown || f.shown(values)).map((f) => (f.type === 'check' ? (
            <label key={f.name} className="flex items-start gap-3 text-sm text-gray-700">
              <input type="checkbox" checked={Boolean(values[f.name])} onChange={(e) => set(f.name, e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-gray-300 text-brand-600" />
              <span>{f.label}{f.hint && <span className="block text-xs text-slate-500">{f.hint}</span>}</span>
            </label>
          ) : (
            <div key={f.name}>
              <label className={labelClass} htmlFor={`pay-${f.name}`}>{f.label}{f.required && ' *'}</label>
              {control(f)}
              {f.hint && <p className="mt-1 text-xs text-slate-500">{f.hint}</p>}
            </div>
          )))}
        </FormSection>
      ))}
      <div ref={notes} role="alert" className="empty:hidden">
        {error && <Notice tone="red">{error}</Notice>}
        {warning && <Notice tone="amber">{warning}</Notice>}
      </div>
    </SlideOver>
  );
}

/** Fetch a file with the person's sign-in and hand it to the browser. */
export async function download(url: string, params: Record<string, string>, name: string, type: string) {
  const { data } = await api.get(url, { params, responseType: 'blob' });
  const link = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement('a');
  a.href = link;
  a.download = name;
  a.click();
  URL.revokeObjectURL(link);
}
