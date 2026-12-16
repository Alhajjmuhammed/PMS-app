'use client';

/** The statutory rates with the month they start in, who entered and who confirmed them, and the payroll settings. */
import { useCallback, useEffect, useRef, useState } from 'react';
import { CheckIcon, PlusIcon, ScaleIcon, TrashIcon } from '@heroicons/react/24/outline';
import { FormPanel, FormSpec, MonthSelect, Notice, PayrollPage, useToast } from '@/components/payroll/parts';
import {
  ConfirmDialog, DetailSection, EmptyState, FormSection, LoadingState, SlideOver, SlideOverActions, TableCard, btnPrimary,
  btnSecondary, inputClass, labelClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { msg, t } from '@/lib/i18n';
import { hotelTime, showDate, toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { PAYROLL, PayrollSettings, Rates, monthName, plain } from '@/lib/payroll';

interface Answer { current: number | null; results: Rates[]; may_confirm: boolean }

const CHECK = msg('Check these rates with your accountant before the first pay run.');
const SDL = [
  { value: 'AUTO', label: msg('From the number of employees in the pay run') },
  { value: 'ALWAYS', label: msg('Always (for example, several hotels of one owner together)') },
  { value: 'NEVER', label: msg('Never (exempt)') },
];
const when = (value: string | null) => (value ? showDate(hotelTime(value)) : '');
const money = (value: string | number) => formatMoney(value, 'TZS');

function bandText(bands: Rates['bands'], i: number): string {
  const next = bands[i + 1];
  return next ? t('{start} to {end}', { start: money(bands[i].over), end: money(next.over) }) : t('Above {amount}', { amount: money(bands[i].over) });
}

function RateDetails({ r }: { r: Rates }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <DetailSection title={t('PAYE per month, residents')} rows={r.bands.map((b, i) => [bandText(r.bands, i), `${plain(b.rate)}%`])} />
      <DetailSection title={t('Other rates')} rows={[
        [t('PAYE, not a tax resident'), t(r.nonresident_after_pension ? '{rate}% of pay after NSSF' : '{rate}% of all taxed pay', { rate: plain(r.nonresident_rate) })],
        [t('PAYE, second employment'), `${plain(r.secondary_rate)}%`],
        [t('NSSF, employee'), `${plain(r.pension_employee_rate)}%`], [t('NSSF, employer'), `${plain(r.pension_employer_rate)}%`],
        [t('SDL, employer'), t('{rate}% from {count} employees', { rate: plain(r.sdl_rate), count: r.sdl_min_employees })],
        [t('WCF, employer'), t(r.wcf_fixed_only ? '{rate}% of basic pay and monthly allowances' : '{rate}% of gross pay', { rate: plain(r.wcf_rate) })],
        [t('HESLB student loan'), t('{rate}% of basic pay', { rate: plain(r.student_loan_rate) })],
      ]} />
    </div>
  );
}

const PERCENTS: [keyof Rates, string][] = [
  ['nonresident_rate', msg('PAYE, not a tax resident (%)')], ['secondary_rate', msg('PAYE, second employment (%)')],
  ['pension_employee_rate', msg('NSSF, employee (%)')], ['pension_employer_rate', msg('NSSF, employer (%)')],
  ['sdl_rate', msg('SDL, employer (%)')], ['wcf_rate', msg('WCF, employer (%)')], ['student_loan_rate', msg('HESLB, of basic pay (%)')],
];
const EMPTY: Rates = {
  id: null, valid_from: '', bands: [{ over: '0', rate: '' }], nonresident_rate: '', nonresident_after_pension: false, secondary_rate: '',
  pension_employee_rate: '', pension_employer_rate: '', sdl_rate: '', sdl_min_employees: 0, wcf_rate: '', wcf_fixed_only: true,
  student_loan_rate: '', note: '', created_by_name: '', created_at: null, confirmed_by_name: '', confirmed_at: null,
};

function RatesForm({ from, onClose, onSaved }: { from: Rates; onClose: () => void; onSaved: () => Promise<void> }) {
  const [r, setR] = useState<Rates>({
    ...from, ...Object.fromEntries(PERCENTS.map(([k]) => [k, plain(from[k] as string)])),
    bands: from.bands.map((b) => ({ over: plain(b.over), rate: plain(b.rate) })),
    valid_from: `${toLocalDateString().slice(0, 7)}-01`, note: '',
  });
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const set = (values: Partial<Rates>) => setR((x) => ({ ...x, ...values }));
  const band = (i: number, values: Partial<Rates['bands'][0]>) => set({ bands: r.bands.map((b, n) => (n === i ? { ...b, ...values } : b)) });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError('');
    try {
      await api.post(`${PAYROLL}rates/`, r);
      await onSaved();
      onClose();
    } catch (err) {
      setError(apiErrorMessage(err, t('The rates could not be saved.')));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };
  const percent = (id: string, value: string, change: (v: string) => void, label?: string) => (
    <input id={id} aria-label={label} type="number" inputMode="decimal" min="0" max="100" step="0.01" required value={value}
      onChange={(e) => change(e.target.value)} className={inputClass} />
  );

  return (
    <SlideOver open onClose={onClose} icon={ScaleIcon} title={t('New rates')} subtitle={t('The old ones stay for the months before')} onSubmit={submit}
      footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={t('Save rates')} />}>
      {error && <Notice tone="red">{error}</Notice>}
      <Notice>{t(CHECK)}</Notice>
      <FormSection title={t('Start')}>
        <div>
          <label className={labelClass} htmlFor="rate-from">{t('First month')}</label>
          <MonthSelect id="rate-from" value={r.valid_from} onChange={(v) => set({ valid_from: v })} />
        </div>
        <div>
          <label className={labelClass} htmlFor="rate-note">{t('Where they come from')}</label>
          <input id="rate-note" maxLength={300} value={r.note} onChange={(e) => set({ note: e.target.value })} className={inputClass} />
        </div>
      </FormSection>
      <FormSection title={t('PAYE per month, residents')}>
        {r.bands.map((b, i) => (
          <div key={i} className="flex items-center gap-2 text-sm text-gray-600">
            <span className="w-12 flex-shrink-0">{t('Above')}</span>
            <input aria-label={t('Band {number} starts at', { number: i + 1 })} type="number" inputMode="numeric" min="0" step="1" required disabled={i === 0} value={b.over}
              onChange={(e) => band(i, { over: e.target.value })} className={inputClass} />
            <div className="w-20 flex-shrink-0">{percent(`band-${i}`, b.rate, (rate) => band(i, { rate }), t('Band {number} rate', { number: i + 1 }))}</div>
            <span>%</span>
            <button type="button" aria-label={t('Remove band {number}', { number: i + 1 })} disabled={i === 0} className="p-1 text-slate-400 hover:text-red-600 disabled:invisible"
              onClick={() => set({ bands: r.bands.filter((_, n) => n !== i) })}><TrashIcon className="h-4 w-4" /></button>
          </div>
        ))}
        <button type="button" className="text-sm font-semibold text-brand-600" onClick={() => set({ bands: [...r.bands, { over: '', rate: '' }] })}>{t('Add a band')}</button>
      </FormSection>
      <FormSection title={t('Other rates')}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {PERCENTS.map(([key, label]) => (
            <div key={key}>
              <label className={labelClass} htmlFor={`rate-${key}`}>{t(label)}</label>
              {percent(`rate-${key}`, r[key] as string, (v) => set({ [key]: v }))}
            </div>
          ))}
          <div>
            <label className={labelClass} htmlFor="rate-min">{t('SDL from this number of employees')}</label>
            <input id="rate-min" type="number" min="0" step="1" required value={r.sdl_min_employees}
              onChange={(e) => set({ sdl_min_employees: e.target.value as unknown as number })} className={inputClass} />
          </div>
        </div>
        {([['nonresident_after_pension', msg('For non-residents, take NSSF off before the tax')],
          ['wcf_fixed_only', msg('WCF counts only basic pay and monthly allowances (not overtime, service charge or bonuses)')]] as const).map(([key, label]) => (
          <label key={key} className="flex items-start gap-3 text-sm text-gray-700">
            <input type="checkbox" checked={r[key]} onChange={(e) => set({ [key]: e.target.checked })} className="mt-0.5 h-4 w-4 rounded border-gray-300" />
            {t(label)}
          </label>
        ))}
      </FormSection>
    </SlideOver>
  );
}

export default function RatesPage() {
  const { can } = usePermissions();
  const edit = can('payroll.rates');
  const [data, setData] = useState<Answer | null>(null);
  const [settings, setSettings] = useState<PayrollSettings | null>(null);
  const [error, setError] = useState('');
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [confirming, setConfirming] = useState<Rates | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, show] = useToast();

  const load = useCallback(async () => {
    try {
      const [r, s] = await Promise.all([api.get<Answer>(`${PAYROLL}rates/`), api.get<PayrollSettings>(`${PAYROLL}settings/`)]);
      setData(r.data);
      setSettings(s.data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, t('The rates could not be loaded.')));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const confirm = async () => {
    if (!confirming || busy) return;
    setBusy(true);
    try {
      await api.post(`${PAYROLL}rates/${confirming.id === null ? '' : `${confirming.id}/`}confirm/`);
      show(t('Rates confirmed'));
      await load();
    } catch (err) {
      show(apiErrorMessage(err, t('The rates could not be confirmed.')), false);
    } finally {
      setBusy(false);
      setConfirming(null);
    }
  };

  const changeSettings = (s: PayrollSettings) => setForm({
    title: t('Payroll settings'),
    sections: [
      {
        title: t('A month of work'),
        fields: [
          { name: 'working_days', label: t('Working days in a month'), type: 'number', step: '0.1', max: 31, required: true, hint: t('One unpaid day takes off the salary divided by this number.') },
          { name: 'working_hours', label: t('Working hours in a month'), type: 'number', step: '0.1', max: 400, required: true, hint: t('One hour of overtime is the salary divided by this number, times the multiplier.') },
          { name: 'overtime_multiplier', label: t('Overtime multiplier'), type: 'number', max: 5, required: true, hint: t('Can be changed for one person in a pay run, for example for public holidays.') },
        ],
      },
      {
        title: t('Checks'),
        fields: [
          { name: 'minimum_wage', label: t('Minimum wage per month, in TZS'), type: 'amount', hint: t('Optional. The pay run warns when a salary is below it.') },
          { name: 'sdl', label: t('SDL applies'), type: 'select', options: SDL },
        ],
      },
    ],
    initial: {
      working_days: plain(s.working_days), working_hours: plain(s.working_hours), overtime_multiplier: plain(s.overtime_multiplier),
      minimum_wage: plain(s.minimum_wage), sdl: s.sdl,
    },
    save: async (v) => {
      await api.patch(`${PAYROLL}settings/`, { ...v, minimum_wage: v.minimum_wage || null });
      show(t('Saved'));
      await load();
    },
  });

  const shownFirst = data && (data.results.find((r) => r.id === data.current) ?? data.results[0]);
  return (
    <PayrollPage title={t('Payroll Rates')} subtitle={t('Tax and contribution rates, each with the month it starts in')} toast={toast}
      actions={edit && data && <button onClick={() => setAdding(true)} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('New rates')}</button>}>
      {error && <Notice tone="red">{error}</Notice>}
      {!data && !error && <LoadingState />}
      {data && <Notice><b>{t(CHECK)}</b>{' '}{t('They change with the law, and this system is not updated by the tax authority. The first approval needs the owner to confirm them.')}</Notice>}
      {data && data.results.length === 0 && (
        <TableCard>
          <EmptyState icon={ScaleIcon} title={t('No rates yet.')}
            text={t('For this place no rates are suggested: Zanzibar and other countries have their own. Ask your accountant and enter them here.')} />
        </TableCard>
      )}
      {data?.results.map((r) => (
        <section key={r.id ?? 'suggested'} className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold text-slate-800">
                {t('From {date}', { date: monthName(r.valid_from) })}
                {r === shownFirst && r.id !== null && r.id === data.current && <span className="ml-2 rounded-full bg-emerald-100 px-2.5 py-1 text-xs text-emerald-700">{t('In use now')}</span>}
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                {r.id === null ? t('Suggested for the Tanzanian mainland, from public pages. Not confirmed by anybody yet.')
                  : [t('Entered by {name} on {date}', { name: r.created_by_name || t('the system'), date: when(r.created_at) }), t(r.note)].filter(Boolean).join(' · ')}
              </p>
              <p className={`text-xs font-semibold ${r.confirmed_at ? 'text-emerald-600' : 'text-amber-700'}`}>
                {r.confirmed_at ? t('Confirmed by {name} on {date}', { name: r.confirmed_by_name, date: when(r.confirmed_at) }) : t('Not confirmed by the owner')}
              </p>
            </div>
            {data.may_confirm && !r.confirmed_at && (
              <button onClick={() => setConfirming(r)} className={btnSecondary}><CheckIcon className="h-4 w-4" />{' '}{t('Confirm these rates')}</button>
            )}
          </div>
          {r === shownFirst ? <div className="mt-4"><RateDetails r={r} /></div> : (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer font-semibold text-brand-600">{t('Show the figures')}</summary>
              <div className="mt-3"><RateDetails r={r} /></div>
            </details>
          )}
        </section>
      ))}
      {settings && (
        <section className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:p-5">
          <div className="mb-4 flex items-center justify-between gap-3">
            <h2 className="font-semibold text-slate-800">{t('Payroll settings')}</h2>
            {edit && <button onClick={() => changeSettings(settings)} className={btnSecondary}>{t('Change')}</button>}
          </div>
          <DetailSection title={t('This hotel')} rows={[
            [t('Working days in a month'), plain(settings.working_days)], [t('Working hours in a month'), plain(settings.working_hours)],
            [t('Overtime multiplier'), plain(settings.overtime_multiplier)],
            [t('Minimum wage per month'), settings.minimum_wage ? money(settings.minimum_wage) : t('Not checked')],
            [t('SDL applies'), t(SDL.find((x) => x.value === settings.sdl)?.label ?? '')],
          ]} />
        </section>
      )}
      {adding && data && <RatesForm from={data.results[0] ?? EMPTY} onClose={() => setAdding(false)}
        onSaved={async () => { show(t('Rates saved. The owner must confirm them before the next approval.')); await load(); }} />}
      {form && <FormPanel spec={form} onClose={() => setForm(null)} />}
      <ConfirmDialog open={!!confirming} danger={false} title={t('Confirm these rates?')} confirmLabel={t('Yes, I checked them')} busy={busy}
        message={t('You confirm that you checked these rates with your accountant. Your name and the time are recorded.')}
        onConfirm={confirm} onCancel={() => setConfirming(null)} />
    </PayrollPage>
  );
}
