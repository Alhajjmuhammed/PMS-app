'use client';

/**
 * The exchange rate of one pay run, for salaries agreed in another currency. It is typed for
 * every month again; an earlier rate is only offered, with its date.
 */
import { useState } from 'react';
import { ConfirmDialog, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { Notice } from '@/components/payroll/parts';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import { PAYROLL, RunCurrency, RunFile, monthName } from '@/lib/payroll';

/** The server's question before it saves a first rate, an unusual one or one far from the last. */
interface Question { last: string | null; usual: string | null; new: string; examples: { agreed: string; paid: string }[] }

const when = (value: string) => showDate(hotelTime(value), false);

function OneCurrency({ run, row, edit, onSaved }: { run: RunFile; row: RunCurrency; edit: boolean; onSaved: (run: RunFile) => void }) {
  const [typing, setTyping] = useState(false);
  const [rate, setRate] = useState('');
  const [question, setQuestion] = useState<Question | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const other = row.unit === run.currency ? row.currency : run.currency;
  const open = typing || !row.rate;
  const old = row.suggestion;
  const id = `rate-${row.currency}`;

  const save = async (confirm: boolean) => {
    if (busy) return;
    setBusy(true);
    setError('');
    setQuestion(null);
    try {
      const { data } = await api.post<RunFile>(`${PAYROLL}runs/${run.id}/exchange-rate/`, {
        currency: row.currency, unit_currency: row.unit, rate, ...(confirm && { confirm: true }),
      });
      setTyping(false);
      onSaved(data);
    } catch (err: any) {
      const data = err?.response?.data;
      if (data?.code === 'confirm_rate') setQuestion(data);
      else setError(apiErrorMessage(err, t('The exchange rate could not be saved.')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2 px-4 py-3">
      {row.rate && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-semibold text-slate-800">{row.text}</p>
            <p className="text-xs text-slate-500">{t('Entered {date} by {name}', { date: when(row.at!), name: row.by_name || t('the system') })}</p>
          </div>
          {edit && !typing && (
            <button type="button" className={btnSecondary} onClick={() => { setRate(String(Number(row.rate))); setTyping(true); }}>{t('Change')}</button>
          )}
        </div>
      )}
      {open && !edit && <p className="text-sm text-slate-600">{t('The rate for {currency} is not entered yet.', { currency: row.currency })}</p>}
      {open && edit && (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); save(false); }}>
          <label className={labelClass} htmlFor={id}>{t('1 {unit} is worth, in {other}', { unit: row.unit, other })} *</label>
          <div className="flex flex-wrap items-center gap-2">
            <input id={id} type="number" inputMode="decimal" min="1" step="0.000001" required value={rate}
              onChange={(e) => setRate(e.target.value)} className={`${inputClass} !w-44`} />
            <button type="submit" disabled={busy} className={btnPrimary}>{busy ? t('Saving…') : t('Save Rate')}</button>
            {typing && <button type="button" className={btnSecondary} onClick={() => { setTyping(false); setError(''); }}>{t('Cancel')}</button>}
          </div>
          {old && (
            <p className="text-xs text-slate-600">
              {old.pay_run ? t('Last used: {rate}, in the pay run of {month} ({date}).', { rate: old.text, month: monthOf(old.pay_run), date: when(old.at) })
                : t('The hotel\'s rate for guests: {rate}, set {date}.', { rate: old.text, date: when(old.at) })}
              {old.unit === row.unit && (
                <button type="button" className="ml-2 font-semibold text-brand-600" onClick={() => setRate(String(Number(old.rate)))}>{t('Use this rate')}</button>
              )}
            </p>
          )}
          <p className="text-xs text-slate-500">{t('Ask your accountant which rate counts for the tax of this month; usually it is the rate of the Bank of Tanzania.')}</p>
          {error && <Notice tone="red">{error}</Notice>}
        </form>
      )}
      <ConfirmDialog open={!!question} title={t('Check the Rate')} confirmLabel={t('Yes, save this rate')} danger={false} busy={busy}
        message={question && (
          <div className="space-y-2">
            <p>{question.usual
              ? tNodes('{rate} is far from the usual rate (about {usual}). Is it right?', { rate: <span className="font-semibold">{question.new}</span>, usual: question.usual })
              : question.last
                ? tNodes('The new rate is very different: {old} → {new}. Is it right?', { old: question.last, new: <span className="font-semibold">{question.new}</span> })
                : tNodes('New rate: {new}. Is it right?', { new: <span className="font-semibold">{question.new}</span> })}</p>
            {question.examples.map((x) => (
              <p key={x.agreed} className="font-semibold text-slate-800">{t('{agreed} agreed is paid as {paid}', { agreed: x.agreed, paid: x.paid })}</p>
            ))}
          </div>
        )}
        onConfirm={() => save(true)} onCancel={() => setQuestion(null)} />
    </div>
  );
}

/** "November 2026" of the server -> in the user's language */
const monthOf = (text: string) => text.replace(/^\w+/, (m) => t(m));

export default function RunExchange({ run, edit, onSaved }: { run: RunFile; edit: boolean; onSaved: (run: RunFile) => void }) {
  if (!run.exchange?.length) return null;
  const fixed = run.status === 'APPROVED' || run.status === 'PAID';
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-100 bg-white shadow-sm">
      <div className="border-b border-slate-100 px-4 py-3">
        <h2 className="text-sm font-semibold text-slate-800">{t('Exchange rate of {month}', { month: monthName(run.month) })}</h2>
        <p className="text-xs text-slate-500">
          {fixed ? t('Salaries agreed in another currency were turned into shillings with this rate. It is fixed with the approval.')
            : t('Somebody here has a salary or allowance agreed in another currency. It becomes shillings with the rate you enter for this month.')}
        </p>
      </div>
      <div className="divide-y divide-slate-100">
        {run.exchange.map((row) => <OneCurrency key={row.currency} run={run} row={row} edit={edit && !fixed} onSaved={onSaved} />)}
      </div>
    </section>
  );
}
