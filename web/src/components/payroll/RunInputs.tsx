'use client';

/** What changes from month to month: days worked, absence, overtime, service charge. One row per person. */
import { inputClass } from '@/components/ui';
import { msg, t } from '@/lib/i18n';
import { PER, RunFile, RunInput, plain } from '@/lib/payroll';

export type Typed = Record<number, Record<Key, string>>;
export type Key = 'units' | 'absent_days' | 'overtime_hours' | 'overtime_multiplier' | 'service_charge';

const COLUMNS: { key: Key; label: string; step: string; max: number; min?: number }[] = [
  { key: 'units', label: msg('Days or hours worked'), step: '0.01', max: 744 },
  { key: 'absent_days', label: msg('Unpaid days'), step: '0.5', max: 31 },
  { key: 'overtime_hours', label: msg('Overtime hours'), step: '0.01', max: 400 },
  { key: 'overtime_multiplier', label: msg('Overtime x'), step: '0.01', max: 5, min: 1 },
  { key: 'service_charge', label: msg('Service charge'), step: '1', max: 999999999 },
];
const NOTHING: Record<Key, string> = { units: '', absent_days: '', overtime_hours: '', overtime_multiplier: '', service_charge: '' };

/** The stored rows as text for the boxes; a zero is shown as an empty box. */
export function typedOf(run: RunFile): Typed {
  const stored = new Map(run.inputs.map((x) => [x.employee, x]));
  const text = (value: string | null | undefined) => (Number(value || 0) ? plain(value) : '');
  return Object.fromEntries(run.people.map((p) => {
    const x: RunInput | undefined = stored.get(p.employee);
    return [p.employee, !x ? { ...NOTHING } : {
      units: plain(x.units),   // 0 days worked is not the same as nothing typed
      absent_days: text(x.absent_days), overtime_hours: text(x.overtime_hours), overtime_multiplier: plain(x.overtime_multiplier),
      service_charge: text(x.service_charge),
    }];
  }));
}

export const rowsOf = (typed: Typed) => Object.entries(typed).map(([employee, x]) => ({
  employee: Number(employee), units: x.units || null, absent_days: x.absent_days || '0', overtime_hours: x.overtime_hours || '0',
  overtime_multiplier: x.overtime_multiplier || null, service_charge: x.service_charge || '0',
}));

export default function RunInputs({ run, typed, multiplier, disabled, onChange }: {
  run: RunFile; typed: Typed; multiplier: string; disabled: boolean; onChange: (employee: number, key: Key, value: string) => void;
}) {
  const grid = 'grid grid-cols-2 gap-x-3 gap-y-2 md:grid-cols-[minmax(9rem,1.6fr)_repeat(5,minmax(5rem,1fr))] md:items-center';
  return (
    <div className="divide-y divide-slate-100">
      <div className={`${grid} bg-slate-50/60 px-4 py-3 text-xs font-semibold text-slate-500 max-md:hidden`}>
        <span>{t('Employee')}</span>
        {COLUMNS.map((c) => <span key={c.key}>{t(c.label)}</span>)}
      </div>
      {run.people.map((p) => (
        <div key={p.employee} className={`${grid} px-4 py-3`}>
          <div className="col-span-2 min-w-0 md:col-span-1">
            <p className="break-words text-sm font-semibold text-slate-800">{p.name}</p>
            <p className="text-xs text-slate-400">{p.number} · {t('paid {how}', { how: t(PER[p.basis]) })}</p>
          </div>
          {COLUMNS.map((c) => {
            // Days worked are typed for people paid by the day or hour; unpaid days for those paid by the month.
            if ((c.key === 'units') === (p.basis === 'MONTHLY') && (c.key === 'units' || c.key === 'absent_days')) {
              return <span key={c.key} className="hidden text-sm text-slate-300 md:block">—</span>;
            }
            const label = c.key === 'units' ? (p.basis === 'DAILY' ? t('Days worked') : t('Hours worked')) : t(c.label);
            return (
              <label key={c.key} className="block min-w-0">
                <span className="mb-1 block text-xs text-slate-500 md:hidden">{label}</span>
                <input type="number" inputMode="decimal" min={c.min ?? 0} max={c.max} step={c.step} disabled={disabled}
                  aria-label={`${label}, ${p.name}`} value={typed[p.employee]?.[c.key] ?? ''}
                  placeholder={c.key === 'overtime_multiplier' ? plain(multiplier) : c.key === 'units' ? (p.basis === 'DAILY' ? t('days') : t('hours')) : '0'}
                  onChange={(e) => onChange(p.employee, c.key, e.target.value)} className={`${inputClass} disabled:bg-slate-50`} />
              </label>
            );
          })}
        </div>
      ))}
    </div>
  );
}
