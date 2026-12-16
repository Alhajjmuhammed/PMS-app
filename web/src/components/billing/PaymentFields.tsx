'use client';

import { useEffect, useRef, useState } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney, hasDecimals } from '@/lib/format';
import {
  CARD_METHODS, MOBILE_MONEY_METHODS, needsReference, referenceLabel, type PaymentOptions,
} from '@/lib/payments';
import { paysOfBill, stepOf } from '@/lib/secondCurrency';
import { FormSection, inputClass, labelClass } from '@/components/ui';
import { t } from '@/lib/i18n';

export interface PaymentForm {
  amount: string;
  payment_method: string;
  reference_number: string;
  card_last_four: string;
  company_account: string;
  /** Second currency the amount was received in ('' = the hotel's own) and the rate shown for it. */
  currency: string;
  rate_id: number | null;
}

export const EMPTY_PAYMENT: PaymentForm = {
  amount: '', payment_method: 'CASH', reference_number: '', card_last_four: '', company_account: '',
  currency: '', rate_id: null,
};

/** Request body of POST /billing/folios/<id>/payments/ (without the idempotency key). */
export function paymentBody(form: PaymentForm): Record<string, unknown> {
  return {
    amount: form.amount,
    payment_method: form.payment_method,
    ...(form.reference_number.trim() ? { reference_number: form.reference_number.trim() } : {}),
    ...(CARD_METHODS.includes(form.payment_method) && form.card_last_four ? { card_last_four: form.card_last_four } : {}),
    ...(form.currency ? { currency: form.currency, rate_id: form.rate_id } : {}),
    ...(form.payment_method === 'CITY_LEDGER' ? { company_account: Number(form.company_account) } : {}),
  };
}

/** The fields of "record a payment" for one folio. Only methods that can be used for it are offered. */
export default function PaymentFields({ folioId, url, given, form, onChange, errors = {}, reload = 0 }: {
  folioId?: number | string;
  /** Where the ways to pay come from, when it is not one folio (all rooms of a booking). */
  url?: string;
  /** Instead of a folio: what can be paid for a bill that does not exist yet (a walk-in guest). */
  given?: PaymentOptions;
  form: PaymentForm;
  onChange: (patch: Partial<PaymentForm>) => void;
  errors?: Record<string, string>;
  /** Raise it after a refused payment: the balance or the exchange rate may have changed. */
  reload?: number;
}) {
  const [options, setOptions] = useState<PaymentOptions | null>(null);
  const [loadError, setLoadError] = useState('');
  const current = useRef(folioId);
  const latest = useRef({ form, options, onChange });
  latest.current = { form, options, onChange };

  /** New options: the amount typed in the other currency follows its rate. */
  const take = (data: PaymentOptions) => {
    const { form: now, options: before, onChange: change } = latest.current;
    const second = data.second_currency;
    setOptions(data);
    if (!now.currency) return;
    if (second?.currency !== now.currency) change({ currency: '', rate_id: null, amount: '' });
    else if (second.rate_id !== now.rate_id) {
      const full = now.amount !== '' && Number(now.amount) === Number(before?.second_currency?.balance);
      change({ rate_id: second.rate_id, ...(full ? { amount: second.balance } : {}) });
    }
  };

  useEffect(() => { if (given) take(given); }, [given]);

  useEffect(() => {
    if (folioId === undefined) return;
    if (current.current !== folioId) setOptions(null);
    current.current = folioId;
    setLoadError('');
    api.get(url ?? `/api/v1/billing/folios/${folioId}/payment-options/`)
      .then((r) => { if (current.current === folioId) take(r.data); })
      .catch((err) => { if (current.current === folioId) setLoadError(apiErrorMessage(err, t('Failed to load the payment methods'))); });
  }, [folioId, url, reload]);

  const methods = (options?.methods ?? []).filter((m) => m.available);
  const method = form.payment_method;
  const loyalty = options?.loyalty;
  const company = options?.company_accounts.find((a) => String(a.id) === form.company_account);
  const referenceNeeded = needsReference(method);
  const second = options?.second_currency ?? null;
  const inSecond = !!second && form.currency === second.currency;
  const due = options ? options.amount_due ?? options.balance : '0';
  const own = options?.currency && !hasDecimals(options.currency) ? String(Number(due)) : due;   // 40570, not 40570.00
  const full = inSecond ? second.balance ?? '0' : own;
  const step = inSecond ? stepOf(second) : '0.01';

  return (
    <FormSection title={t('Payment Details')}>
      {loadError && <p className="text-sm text-red-600">{loadError}</p>}
      {second && methods.find((m) => m.value === method)?.second_currency && (
        <div>
          <label className={labelClass} htmlFor="pay-currency">{t('Currency received')}</label>
          <select id="pay-currency" value={form.currency} className={inputClass}
            onChange={(e) => onChange({ currency: e.target.value, rate_id: e.target.value ? second.rate_id : null, amount: '' })}>
            <option value="">{options?.currency}</option>
            <option value={second.currency}>{second.currency}</option>
          </select>
          <p className="mt-1 text-xs text-slate-500">
            {t('Balance: {due} or {second} ({rate})', { due: formatMoney(due, options?.currency), second: formatMoney(second.balance, second.currency), rate: second.rate_text })}
          </p>
        </div>
      )}
      <div>
        <label className={labelClass} htmlFor="pay-amount">{inSecond ? t('Amount received in {currency} *', { currency: second.currency }) : t('Amount received *')}</label>
        <div className="flex gap-2">
          <input id="pay-amount" type="number" min={step} step={step} required value={form.amount}
            onChange={(e) => onChange({ amount: e.target.value })} placeholder={step === '1' ? '0' : '0.00'} className={inputClass} />
          {options && Number(full) > 0 && (
            <button type="button" onClick={() => onChange({ amount: full })}
              className="shrink-0 px-3 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50">
              {t('Full balance')}
            </button>
          )}
        </div>
        {inSecond && Number(form.amount) > 0 && (
          <p className="mt-1 text-xs text-slate-500">
            {t('Pays {amount} of the bill at {rate}.', { amount: formatMoney(paysOfBill(form.amount, second, due), options?.currency), rate: second.rate_text })}
          </p>
        )}
        {errors.amount && <p className="mt-1 text-xs text-red-600">{errors.amount}</p>}
      </div>
      <div>
        <label className={labelClass} htmlFor="pay-method">{t('Payment Method')}</label>
        <select id="pay-method" value={method} className={inputClass}
          onChange={(e) => {
            const next = methods.find((m) => m.value === e.target.value);
            onChange({
              payment_method: e.target.value, reference_number: '', card_last_four: '',
              ...(form.currency && !next?.second_currency ? { currency: '', rate_id: null, amount: '' } : {}),
            });
          }}>
          {methods.length === 0 && <option value="CASH">{t('Cash')}</option>}
          {methods.map((m) => <option key={m.value} value={m.value}>{t(m.label)}</option>)}
        </select>
        {MOBILE_MONEY_METHODS.includes(method) && (
          <p className="mt-1 text-xs text-slate-500">
            {t("Record money you have already received on the hotel's number. Nothing is sent to the guest's phone.")}
          </p>
        )}
        {method === 'LOYALTY' && loyalty && (
          <p className="mt-1 text-xs text-slate-500">
            {t('{points} points, worth up to {amount} on this bill.', { points: loyalty.points.toLocaleString('en-US'), amount: formatMoney(loyalty.max_amount) })}
          </p>
        )}
      </div>

      {method === 'CITY_LEDGER' && (
        <div>
          <label className={labelClass} htmlFor="pay-company">{t('Company that pays later *')}</label>
          <select id="pay-company" required value={form.company_account} className={inputClass}
            onChange={(e) => onChange({ company_account: e.target.value })}>
            <option value="">{t('Choose a company')}</option>
            {options?.company_accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          {company && (
            <p className="mt-1 text-xs text-slate-500">
              {t('Owes {amount} now', { amount: formatMoney(company.owed) })}
              {company.credit_left !== null && ` · ${t('can still take {amount}', { amount: formatMoney(company.credit_left) })}`}
            </p>
          )}
        </div>
      )}

      <div>
        <label className={labelClass} htmlFor="pay-reference">
          {referenceLabel(method)}{referenceNeeded ? ' *' : <span className="text-gray-400 font-normal"> {t('(optional)')}</span>}
        </label>
        <input id="pay-reference" value={form.reference_number} required={referenceNeeded} maxLength={100}
          onChange={(e) => onChange({ reference_number: e.target.value })} className={inputClass} />
        {errors.reference_number && <p className="mt-1 text-xs text-red-600">{errors.reference_number}</p>}
      </div>

      {CARD_METHODS.includes(method) && (
        <div>
          <label className={labelClass} htmlFor="pay-card">
            {t('Card Last 4 Digits')} <span className="text-gray-400 font-normal">{t('(optional)')}</span>
          </label>
          <input id="pay-card" maxLength={4} pattern="\d{4}" inputMode="numeric" value={form.card_last_four}
            onChange={(e) => onChange({ card_last_four: e.target.value })} placeholder="1234" className={inputClass} />
          {errors.card_last_four && <p className="mt-1 text-xs text-red-600">{errors.card_last_four}</p>}
        </div>
      )}
    </FormSection>
  );
}
