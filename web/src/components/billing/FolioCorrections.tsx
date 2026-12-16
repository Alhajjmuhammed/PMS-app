'use client';

import { useState } from 'react';
import api from '@/lib/api';
import { formatMoney } from '@/lib/format';
import {
  MONEY_METHODS, NOT_MONEY, needsReference, referenceLabel, type FolioDiscount, type FolioPayment,
} from '@/lib/payments';
import { stepFor } from '@/lib/secondCurrency';
import { sendError, sendOnce } from '@/lib/requestKey';
import { ArrowUturnLeftIcon, NoSymbolIcon, ReceiptPercentIcon } from '@heroicons/react/24/outline';
import { DetailSection, FormSection, SlideOver, SlideOverActions, inputClass, labelClass } from '@/components/ui';
import { msg, t, tServer } from '@/lib/i18n';
import { parseLocalDate, showDate } from '@/lib/dates';

export type Correction =
  | { kind: 'void'; payment: FolioPayment }
  | { kind: 'void-charge'; charge: { id: number; description: string; amount: string; tax_amount: string; charge_date: string } }
  | { kind: 'refund'; payment: FolioPayment }
  | { kind: 'discount' }
  | { kind: 'cancel-discount'; discount: FolioDiscount };

const TITLES = {
  void: msg('Void Payment'), 'void-charge': msg('Void Charge'), refund: msg('Refund Payment'), discount: msg('Give Discount'), 'cancel-discount': msg('Cancel Discount'),
};
const DONE = {
  void: msg('Payment voided'), 'void-charge': msg('Charge voided'), refund: msg('Refund recorded'), discount: msg('Discount given'), 'cancel-discount': msg('Discount cancelled'),
};
const ICONS = {
  void: NoSymbolIcon, 'void-charge': NoSymbolIcon, refund: ArrowUturnLeftIcon, discount: ReceiptPercentIcon, 'cancel-discount': NoSymbolIcon,
};

/** Void a payment or a charge, refund a payment, give or cancel a discount. Mount it with a `key` per correction. */
export default function FolioCorrections({ folioId, amountDue, correction, onClose, onDone }: {
  folioId: number;
  /** What the guest owes now, in the hotel's currency (below zero: the hotel owes him). */
  amountDue?: string;
  correction: Correction;
  onClose: () => void;
  /** Called with the changed folio. */
  onDone: (folio: any, message: string) => void;
}) {
  const { kind } = correction;
  const payment = 'payment' in correction ? correction.payment : null;
  const noMoney = !!payment && NOT_MONEY.includes(payment.payment_method);
  // Received in the second currency: given back in it too, at the payment's own rate.
  const received = payment?.received ?? null;
  const refundable = (received ? payment!.refundable_received : payment?.refundable_amount) ?? '0';
  const step = received ? stepFor(received.currency) : '0.01';
  const [reason, setReason] = useState('');
  const [amount, setAmount] = useState(kind === 'refund' ? refundable : '');
  const [type, setType] = useState<'PERCENT' | 'AMOUNT'>('PERCENT');
  const [method, setMethod] = useState(payment && !noMoney ? payment.payment_method : 'CASH');
  const [reference, setReference] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  // Giving money of a settled bill back leaves the guest owing it again
  const inBill = received ? (Number(amount) * Number(payment!.refundable_amount)) / Number(refundable) : Number(amount);
  const owesAgain = kind === 'refund' && amountDue !== undefined && Number(amountDue) <= 0
    ? Math.max(Math.round((Number(amountDue) + (inBill || 0)) * 100) / 100, 0) : 0;

  const send = () => {
    switch (correction.kind) {
      case 'void':
        return api.post(`/api/v1/billing/payments/${correction.payment.id}/void/`, { reason });
      case 'void-charge':
        return api.post(`/api/v1/billing/charges/${correction.charge.id}/void/`, { reason });
      case 'refund':
        return sendOnce(`refund:${correction.payment.id}`, (key) =>
          api.post(`/api/v1/billing/payments/${correction.payment.id}/refund/`, {
            amount, reason, idempotency_key: key,
            ...(received ? { currency: received.currency } : {}),
            ...(noMoney ? {} : { payment_method: method, reference_number: reference.trim() }),
          }));
      case 'discount':
        return sendOnce(`discount:${folioId}`, (key) =>
          api.post(`/api/v1/billing/folios/${folioId}/discounts/`, {
            discount_type: type, value: amount, reason, idempotency_key: key,
          }));
      case 'cancel-discount':
        return api.post(`/api/v1/billing/discounts/${correction.discount.id}/cancel/`, { reason });
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSaving(true);
    setError('');
    try {
      const r = await send();
      onDone(r.data, t(DONE[kind]));
    } catch (err) {
      setError(sendError(err, t('Not possible')));
    } finally {
      setSaving(false);
    }
  };

  const explain = {
    void: t('Use this for a payment that was recorded by mistake. It stays in the list, marked as voided, and no longer counts.'),
    'void-charge': t('Use this for a charge that was posted by mistake. It stays on the bill, and a second line of today takes the amount and its tax off again. An invoice that was already issued does not change.'),
    refund: t('Record money given back to the guest. The first payment stays as it is.'),
    discount: t('The discount is taken off the charges that are on the folio now, before tax. The tax goes down with it.'),
    'cancel-discount': t('The discount is taken back and the charges count in full again.'),
  }[kind];

  return (
    <SlideOver open onClose={onClose} icon={ICONS[kind]} title={t(TITLES[kind])}
      subtitle={payment ? payment.payment_number : undefined} onSubmit={submit}
      footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={t(TITLES[kind])} />}>
      {error && <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">{error}</p>}
      <p className="text-sm text-slate-600">{explain}</p>

      {payment && (
        <DetailSection title={t('Payment')} rows={[
          [t('Method'), t(payment.method_label)],
          [t('Amount'), formatMoney(payment.amount)],
          ...(received ? [
            [t('Received'), formatMoney(received.amount, received.currency)], [t('Exchange rate'), received.rate_text],
          ] as [string, string][] : []),
          ...(kind === 'refund' ? [[
            t('Can be refunded'),
            received ? `${formatMoney(refundable, received.currency)} (${formatMoney(payment.refundable_amount)})`
              : formatMoney(refundable),
          ] as [string, string]] : []),
          ...(payment.reference ? [[t('Reference'), payment.reference] as [string, string]] : []),
        ]} />
      )}
      {correction.kind === 'void-charge' && (
        <DetailSection title={t('Charge')} rows={[
          [t('Description'), tServer(correction.charge.description)], [t('Date'), showDate(parseLocalDate(correction.charge.charge_date))],
          [t('Amount before tax'), formatMoney(correction.charge.amount)], [t('Tax'), formatMoney(correction.charge.tax_amount)],
        ]} />
      )}
      {correction.kind === 'cancel-discount' && (
        <DetailSection title={t('Discount')} rows={[
          [t('Amount before tax'), formatMoney(correction.discount.amount)], [t('Reason'), correction.discount.reason],
        ]} />
      )}

      <FormSection title={t('Details')}>
        {kind === 'discount' && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass} htmlFor="disc-type">{t('Type')}</label>
              <select id="disc-type" value={type} onChange={(e) => setType(e.target.value as 'PERCENT' | 'AMOUNT')} className={inputClass}>
                <option value="PERCENT">{t('Percent')}</option>
                <option value="AMOUNT">{t('Amount')}</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="disc-value">{type === 'PERCENT' ? t('Percent *') : t('Amount before tax *')}</label>
              <input id="disc-value" type="number" min="0.01" step="0.01" max={type === 'PERCENT' ? 100 : undefined} required
                value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
            </div>
          </div>
        )}
        {kind === 'refund' && (
          <div>
            <label className={labelClass} htmlFor="ref-amount">{received ? t('Amount given back in {currency} *', { currency: received.currency }) : t('Amount given back *')}</label>
            <input id="ref-amount" type="number" min={step} step={step} max={refundable} required
              value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
            {owesAgain > 0 && (
              <p role="alert" className="mt-2 bg-amber-50 border border-amber-200 text-amber-800 text-sm rounded-lg px-4 py-3">
                {t('This bill is settled. After this refund the guest owes {amount} again and the bill is open.', { amount: formatMoney(owesAgain) })}
                {' '}{t('Was a charge wrong? Then void that charge too, so that nothing stays owed.')}
              </p>
            )}
          </div>
        )}
        {kind === 'refund' && !noMoney && (
          <>
            <div>
              <label className={labelClass} htmlFor="ref-method">{t('Given back by')}</label>
              <select id="ref-method" value={method} onChange={(e) => setMethod(e.target.value)} className={inputClass}>
                {MONEY_METHODS.map((m) => <option key={m.value} value={m.value}>{t(m.label)}</option>)}
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="ref-reference">
                {referenceLabel(method)}{needsReference(method) ? ' *' : <span className="text-gray-400 font-normal"> {t('(optional)')}</span>}
              </label>
              <input id="ref-reference" value={reference} required={needsReference(method)} maxLength={100}
                onChange={(e) => setReference(e.target.value)} className={inputClass} />
            </div>
          </>
        )}
        <div>
          <label className={labelClass} htmlFor="corr-reason">{t('Reason *')}</label>
          <textarea id="corr-reason" required rows={3} maxLength={255} value={reason}
            onChange={(e) => setReason(e.target.value)} className={inputClass} />
        </div>
      </FormSection>
    </SlideOver>
  );
}
