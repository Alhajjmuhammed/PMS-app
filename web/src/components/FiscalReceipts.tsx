'use client';

/**
 * TRA receipts of a folio. The receipt itself is issued on the hotel's EFD machine or
 * VFD app; here staff write down its details. Corrections need a reason and are for
 * people with billing.fiscal_correct; every change stays in the history.
 */
import { useCallback, useEffect, useState } from 'react';
import { PencilSquareIcon, PlusIcon, ReceiptPercentIcon, TrashIcon } from '@heroicons/react/24/outline';
import { FormSection, SlideOver, SlideOverActions, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';

type Details = Record<'receipt_number' | 'verification_code' | 'receipt_date' | 'receipt_time' | 'verification_url', string>;

interface Receipt extends Details {
  id: number;
  is_removed: boolean;
  changes: { action: string; before: Partial<Details>; after: Partial<Details>; reason: string; by_name: string; at: string }[];
}

const LABELS: Record<keyof Details, string> = {
  receipt_number: msg('Receipt no.'), verification_code: msg('Verification code'), receipt_date: msg('Date'),
  receipt_time: msg('Time'), verification_url: msg('Link'),
};
const FIELDS = Object.keys(LABELS) as (keyof Details)[];
const EMPTY: Details = {
  receipt_number: '', verification_code: '', receipt_date: '', receipt_time: '', verification_url: '',
};

/** "Receipt no.: 12 → 21, Date: ..." for a correction. */
export function changedText(before: Partial<Details>, after: Partial<Details>): string {
  return FIELDS.filter((f) => (before[f] ?? '') !== (after[f] ?? ''))
    .map((f) => `${t(LABELS[f])}: ${before[f] || t('empty')} → ${after[f] || t('empty')}`).join(', ');
}

export default function FiscalReceipts({ folioId }: { folioId: string | number }) {
  const { can, canAny } = usePermissions();
  const canRecord = canAny('billing.payment', 'billing.close');
  const canCorrect = can('billing.fiscal_correct');
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const [error, setError] = useState('');
  // What the panel does: record a new receipt, or correct / remove this one.
  const [panel, setPanel] = useState<{ mode: 'record' } | { mode: 'correct' | 'remove'; receipt: Receipt } | null>(null);
  const [form, setForm] = useState<Details>(EMPTY);
  const [reason, setReason] = useState('');
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setReceipts((await api.get<Receipt[]>(`/api/v1/billing/folios/${folioId}/fiscal-receipts/`)).data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to load the TRA receipts')));
    }
  }, [folioId]);

  useEffect(() => { load(); }, [load]);

  const open = (next: NonNullable<typeof panel>) => {
    setForm(next.mode === 'correct'
      ? { ...EMPTY, ...Object.fromEntries(FIELDS.map((f) => [f, next.receipt[f]])), receipt_time: next.receipt.receipt_time.slice(0, 5) }
      : EMPTY);
    setReason('');
    setFormError('');
    setPanel(next);
  };
  const close = useCallback(() => setPanel(null), []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!panel) return;
    setSaving(true);
    setFormError('');
    try {
      if (panel.mode === 'record') await api.post(`/api/v1/billing/folios/${folioId}/fiscal-receipts/`, form);
      else if (panel.mode === 'correct') await api.patch(`/api/v1/billing/fiscal-receipts/${panel.receipt.id}/`, { ...form, reason });
      else await api.post(`/api/v1/billing/fiscal-receipts/${panel.receipt.id}/remove/`, { reason });
      setPanel(null);
      await load();
    } catch (err) {
      setFormError(apiErrorMessage(err, t('Failed to save')));
    } finally {
      setSaving(false);
    }
  };

  const input = (key: keyof Details, props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <div>
      <label htmlFor={`fr-${key}`} className={labelClass}>
        {t(LABELS[key])} {props.required ? '*' : <span className="font-normal text-gray-400">{t('(optional)')}</span>}
      </label>
      <input id={`fr-${key}`} value={form[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
        className={inputClass} {...props} />
    </div>
  );

  const title = panel?.mode === 'correct' ? t('Correct TRA Receipt')
    : panel?.mode === 'remove' ? t('Remove TRA Receipt') : t('Record TRA Receipt');

  return (
    <section className="rounded-2xl border border-slate-100 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
        <div>
          <h2 className="font-semibold text-slate-800">{t('TRA receipt')}</h2>
          <p className="text-xs text-slate-400">
            {t('Issue the receipt on the EFD machine or VFD app first, then record it here. This system does not send anything to the TRA.')}
          </p>
        </div>
        {canRecord && (
          <button type="button" onClick={() => open({ mode: 'record' })} className={btnSecondary}>
            <PlusIcon className="h-4 w-4" />{' '}{t('Record TRA receipt')}
          </button>
        )}
      </div>

      {error && <p className="px-5 py-3 text-sm text-red-600">{error}</p>}
      {!error && receipts.length === 0 && (
        <p className="px-5 py-6 text-sm text-slate-400">{t('No TRA receipt recorded for this folio.')}</p>
      )}
      <ul className="divide-y divide-slate-50">
        {receipts.map((r) => (
          <li key={r.id} className="px-5 py-3 text-sm">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className={r.is_removed ? 'text-slate-400 line-through' : 'font-semibold text-slate-800'}>
                {r.receipt_number}
              </span>
              <span className="text-slate-500">{t('Code {verification_code}', { verification_code: r.verification_code })}</span>
              <span className="text-slate-500">{r.receipt_date} {r.receipt_time.slice(0, 5)}</span>
              {r.verification_url && !r.is_removed && (
                <a href={r.verification_url} target="_blank" rel="noopener noreferrer" className="text-brand-600 hover:underline">
                  {t('Open link')}
                </a>
              )}
              {r.is_removed && <span className="text-xs font-semibold text-red-600">{t('Removed')}</span>}
              <span className="flex-1" />
              {canCorrect && !r.is_removed && (
                <>
                  <button type="button" title={t('Correct')} aria-label={t('Correct')} onClick={() => open({ mode: 'correct', receipt: r })}
                    className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"><PencilSquareIcon className="h-4 w-4" /></button>
                  <button type="button" title={t('Remove')} aria-label={t('Remove')} onClick={() => open({ mode: 'remove', receipt: r })}
                    className="rounded-lg p-1.5 text-red-500 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                </>
              )}
            </div>
            {r.changes.map((c, i) => (
              <p key={i} className="text-xs text-slate-400">
                {t('{action} by {by_name}, {at}', { action: t(c.action), by_name: c.by_name, at: hotelTime(c.at).toLocaleString(dateLocale('en-GB'), { dateStyle: 'medium', timeStyle: 'short' }) })}
                {c.reason && ` · ${c.reason}`}{c.action === 'Corrected' && ` · ${changedText(c.before, c.after)}`}
              </p>
            ))}
          </li>
        ))}
      </ul>

      <SlideOver
        open={!!panel}
        onClose={close}
        icon={ReceiptPercentIcon}
        title={title}
        subtitle={panel && panel.mode !== 'record' ? t('Receipt {receipt_number}', { receipt_number: panel.receipt.receipt_number }) : t('As printed on the receipt')}
        onSubmit={save}
        footer={<SlideOverActions onCancel={close} saving={saving} saveLabel={panel?.mode === 'remove' ? t('Remove') : t('Save')} />}
      >
        {formError && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{formError}</p>}
        {panel?.mode !== 'remove' && (
          <FormSection title={t('Receipt Details')}>
            {input('receipt_number', { required: true, maxLength: 50 })}
            {input('verification_code', { required: true, maxLength: 50 })}
            <div className="grid grid-cols-2 gap-3">
              {input('receipt_date', { required: true, type: 'date' })}
              {input('receipt_time', { required: true, type: 'time' })}
            </div>
            {input('verification_url', { type: 'url', maxLength: 300, pattern: 'https://.+', placeholder: 'https://', title: t('A link that starts with https://') })}
          </FormSection>
        )}
        {panel && panel.mode !== 'record' && (
          <FormSection title={t('Reason')}>
            <div>
              <label htmlFor="fr-reason" className={labelClass}>
                {panel.mode === 'remove' ? t('Why is it removed? *') : t('What was wrong? *')}
              </label>
              <input id="fr-reason" required maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
              <p className="mt-1 text-xs text-gray-500">{t('The old details and your name stay in the history.')}</p>
            </div>
          </FormSection>
        )}
      </SlideOver>
    </section>
  );
}
