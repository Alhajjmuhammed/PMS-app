'use client';

import { useState } from 'react';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import {
  MONEY_METHODS, NOT_MONEY, needsReference, referenceLabel, type FolioDiscount, type FolioPayment,
} from '@/lib/payments';
import { stepFor } from '@/lib/secondCurrency';
import { isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '@/lib/requestKey';
import { ArrowUturnLeftIcon, NoSymbolIcon, ReceiptPercentIcon } from '@heroicons/react/24/outline';
import { DetailSection, FormSection, SlideOver, SlideOverActions, inputClass, labelClass } from '@/components/ui';

export type Correction =
  | { kind: 'void'; payment: FolioPayment }
  | { kind: 'refund'; payment: FolioPayment }
  | { kind: 'discount' }
  | { kind: 'cancel-discount'; discount: FolioDiscount };

const TITLES = {
  void: 'Void Payment', refund: 'Refund Payment', discount: 'Give Discount', 'cancel-discount': 'Cancel Discount',
};
const DONE = {
  void: 'Payment voided', refund: 'Refund recorded', discount: 'Discount given', 'cancel-discount': 'Discount cancelled',
};
const ICONS = {
  void: NoSymbolIcon, refund: ArrowUturnLeftIcon, discount: ReceiptPercentIcon, 'cancel-discount': NoSymbolIcon,
};

/** Void or refund a payment, give or cancel a discount. Mount it with a `key` per correction. */
export default function FolioCorrections({ folioId, correction, onClose, onDone }: {
  folioId: number;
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

  const send = () => {
    switch (correction.kind) {
      case 'void':
        return api.post(`/api/v1/billing/payments/${correction.payment.id}/void/`, { reason });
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
      onDone(r.data, DONE[kind]);
    } catch (err) {
      setError(isDefiniteAnswer(err) ? apiErrorMessage(err, 'Not possible') : NO_ANSWER_TEXT);
    } finally {
      setSaving(false);
    }
  };

  const explain = {
    void: 'Use this for a payment that was recorded by mistake. It stays in the list, marked as voided, and no longer counts.',
    refund: 'Record money given back to the guest. The first payment stays as it is.',
    discount: 'The discount is taken off the charges that are on the folio now, before tax. The tax goes down with it.',
    'cancel-discount': 'The discount is taken back and the charges count in full again.',
  }[kind];

  return (
    <SlideOver open onClose={onClose} icon={ICONS[kind]} title={TITLES[kind]}
      subtitle={payment ? payment.payment_number : undefined} onSubmit={submit}
      footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={TITLES[kind]} />}>
      {error && <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">{error}</p>}
      <p className="text-sm text-slate-600">{explain}</p>

      {payment && (
        <DetailSection title="Payment" rows={[
          ['Method', payment.method_label],
          ['Amount', formatMoney(payment.amount)],
          ...(received ? [
            ['Received', formatMoney(received.amount, received.currency)], ['Exchange rate', received.rate_text],
          ] as [string, string][] : []),
          ...(kind === 'refund' ? [[
            'Can be refunded',
            received ? `${formatMoney(refundable, received.currency)} (${formatMoney(payment.refundable_amount)})`
              : formatMoney(refundable),
          ] as [string, string]] : []),
          ...(payment.reference ? [['Reference', payment.reference] as [string, string]] : []),
        ]} />
      )}
      {correction.kind === 'cancel-discount' && (
        <DetailSection title="Discount" rows={[
          ['Amount before tax', formatMoney(correction.discount.amount)], ['Reason', correction.discount.reason],
        ]} />
      )}

      <FormSection title="Details">
        {kind === 'discount' && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass} htmlFor="disc-type">Type</label>
              <select id="disc-type" value={type} onChange={(e) => setType(e.target.value as 'PERCENT' | 'AMOUNT')} className={inputClass}>
                <option value="PERCENT">Percent</option>
                <option value="AMOUNT">Amount</option>
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="disc-value">{type === 'PERCENT' ? 'Percent *' : 'Amount before tax *'}</label>
              <input id="disc-value" type="number" min="0.01" step="0.01" max={type === 'PERCENT' ? 100 : undefined} required
                value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
            </div>
          </div>
        )}
        {kind === 'refund' && (
          <div>
            <label className={labelClass} htmlFor="ref-amount">Amount given back{received ? ` in ${received.currency}` : ''} *</label>
            <input id="ref-amount" type="number" min={step} step={step} max={refundable} required
              value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
          </div>
        )}
        {kind === 'refund' && !noMoney && (
          <>
            <div>
              <label className={labelClass} htmlFor="ref-method">Given back by</label>
              <select id="ref-method" value={method} onChange={(e) => setMethod(e.target.value)} className={inputClass}>
                {MONEY_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="ref-reference">
                {referenceLabel(method)}{needsReference(method) ? ' *' : <span className="text-gray-400 font-normal"> (optional)</span>}
              </label>
              <input id="ref-reference" value={reference} required={needsReference(method)} maxLength={100}
                onChange={(e) => setReference(e.target.value)} className={inputClass} />
            </div>
          </>
        )}
        <div>
          <label className={labelClass} htmlFor="corr-reason">Reason *</label>
          <textarea id="corr-reason" required rows={3} maxLength={255} value={reason}
            onChange={(e) => setReason(e.target.value)} className={inputClass} />
        </div>
      </FormSection>
    </SlideOver>
  );
}
