'use client';

import { useState, useEffect, useRef, Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { fieldErrors, formatMoney } from '@/lib/format';
import { apiErrorMessage } from '@/lib/apiErrors';
import clsx from 'clsx';
import { CreditCardIcon, ArrowLeftIcon, DocumentTextIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, FormSection, Toast, LoadingState, EmptyState,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';

interface Folio {
  id: number;
  folio_number: string;
  guest_name: string;
  room_number: string;
  balance: string;
  status: string;
}

const PAYMENT_METHODS = [
  { value: 'CASH', label: 'Cash' },
  { value: 'CREDIT_CARD', label: 'Credit Card' },
  { value: 'DEBIT_CARD', label: 'Debit Card' },
  { value: 'BANK_TRANSFER', label: 'Bank Transfer' },
  { value: 'CITY_LEDGER', label: 'City Ledger' },
  { value: 'VOUCHER', label: 'Voucher' },
];

const CARD_METHODS = ['CREDIT_CARD', 'DEBIT_CARD'];

function PaymentForm() {
  const router = useRouter();
  const params = useSearchParams();
  const folioId = params.get('folio_id');
  const [folio, setFolio] = useState<Folio | null>(null);
  const [loading, setLoading] = useState(false);
  // Stays true after a successful submit so the form cannot be re-submitted
  // during the delayed redirect (would record the payment twice).
  const [submitted, setSubmitted] = useState(false);
  const submittingRef = useRef(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [fetching, setFetching] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [form, setForm] = useState({
    amount: '',
    payment_method: 'CASH',
    reference_number: '',
    card_last_four: '',
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    if (!folioId) return;
    setFetching(true);
    api.get(`/api/v1/billing/folios/${folioId}/`)
      .then(r => setFolio(r.data))
      .catch((err) => showToast(apiErrorMessage(err, 'Failed to load folio'), false))
      .finally(() => setFetching(false));
  }, [folioId]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!folioId) { showToast('No folio selected', false); return; }
    if (submittingRef.current || submitted) return;
    submittingRef.current = true;
    setErrors({});
    setLoading(true);
    try {
      const payload: Record<string, unknown> = {
        amount: parseFloat(form.amount),
        payment_method: form.payment_method,
      };
      if (form.reference_number) payload.reference_number = form.reference_number;
      if (CARD_METHODS.includes(form.payment_method) && form.card_last_four)
        payload.card_last_four = form.card_last_four;

      await api.post(`/api/v1/billing/folios/${folioId}/payments/`, payload);
      setSubmitted(true);
      showToast('Payment recorded successfully');
      setTimeout(() => router.push(`/billing/${folioId}`), 1200);
    } catch (e: any) {
      submittingRef.current = false;
      setErrors(fieldErrors(e?.response?.data));
      showToast(apiErrorMessage(e, 'Payment failed'), false);
    } finally {
      setLoading(false);
    }
  };

  const goBack = () => folioId ? router.push(`/billing/${folioId}`) : router.back();

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={CreditCardIcon}
          title="Record Payment"
          subtitle="Apply a payment to folio"
          crumbs={[
            { label: 'Billing', href: '/billing' },
            ...(folioId ? [{ label: `Folio #${folioId}`, href: `/billing/${folioId}` }] : []),
          ]}
          actions={
            <button onClick={goBack} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> Back
            </button>
          }
        />

        {!folioId ? (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm max-w-2xl">
            <EmptyState icon={DocumentTextIcon} title="No folio selected." text="Open a folio in Billing and use Add Payment." />
          </div>
        ) : fetching ? (
          <LoadingState />
        ) : (
          <form onSubmit={handleSubmit} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-6 max-w-2xl">

            {folio && (
              <div className="flex justify-between items-start bg-slate-50 rounded-xl px-4 py-3">
                <div>
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">Folio</p>
                  <p className="font-semibold text-slate-900">{folio.folio_number}</p>
                  <p className="text-sm text-slate-500 mt-0.5">{folio.guest_name} · Room {folio.room_number}</p>
                </div>
                <div className="text-right">
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">Balance</p>
                  <p className={clsx(
                    'text-xl font-bold',
                    parseFloat(folio.balance) > 0 ? 'text-red-600' : 'text-emerald-600'
                  )}>
                    {formatMoney(folio.balance)}
                  </p>
                </div>
              </div>
            )}

            <FormSection title="Payment Details">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>Amount *</label>
                  <input
                    type="number" min="0.01" step="0.01" required
                    value={form.amount}
                    onChange={e => setForm(f => ({ ...f, amount: e.target.value }))}
                    placeholder="0.00"
                    className={inputClass}
                  />
                  {errors.amount && <p className="mt-1 text-xs text-red-600">{errors.amount}</p>}
                </div>
                <div>
                  <label className={labelClass}>Payment Method</label>
                  <select value={form.payment_method}
                    onChange={e => setForm(f => ({ ...f, payment_method: e.target.value }))}
                    className={inputClass}>
                    {PAYMENT_METHODS.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
                  </select>
                </div>
              </div>

              <div>
                <label className={labelClass}>Reference Number</label>
                <input value={form.reference_number}
                  onChange={e => setForm(f => ({ ...f, reference_number: e.target.value }))}
                  placeholder="Optional transaction reference"
                  className={inputClass} />
              </div>

              {CARD_METHODS.includes(form.payment_method) && (
                <div>
                  <label className={labelClass}>Card Last 4 Digits</label>
                  <input
                    maxLength={4} pattern="\d{4}"
                    value={form.card_last_four}
                    onChange={e => setForm(f => ({ ...f, card_last_four: e.target.value }))}
                    placeholder="1234"
                    className={inputClass} />
                  {errors.card_last_four && <p className="mt-1 text-xs text-red-600">{errors.card_last_four}</p>}
                </div>
              )}
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={goBack} className={btnSecondary}>
                Cancel
              </button>
              <button type="submit" disabled={loading || submitted} className={btnPrimary}>
                {loading ? 'Processing...' : submitted ? 'Payment recorded' : 'Record Payment'}
              </button>
            </div>

          </form>
        )}

      </div>
    </Layout>
  );
}

export default function PaymentsPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-slate-400">Loading...</div>}>
      <PaymentForm />
    </Suspense>
  );
}
