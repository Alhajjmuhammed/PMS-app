'use client';

import { useState, useEffect, useRef, Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { fieldErrors, formatMoney } from '@/lib/format';
import { apiErrorMessage } from '@/lib/apiErrors';
import type { SecondCurrency } from '@/lib/secondCurrency';
import { forgetRecordedKey, isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '@/lib/requestKey';
import PaymentFields, { EMPTY_PAYMENT, paymentBody } from '@/components/billing/PaymentFields';
import clsx from 'clsx';
import { CreditCardIcon, ArrowLeftIcon, DocumentTextIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, Toast, LoadingState, EmptyState, btnPrimary, btnSecondary,
} from '@/components/ui';
import { t } from '@/lib/i18n';

interface Folio {
  id: number;
  folio_number: string;
  guest_name: string;
  room_number: string;
  balance: string;
  amount_due: string;
  second_currency: SecondCurrency | null;
  status: string;
}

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
  const [form, setForm] = useState(EMPTY_PAYMENT);
  const [reload, setReload] = useState(0);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    if (!folioId) return;
    setFetching(true);
    api.get(`/api/v1/billing/folios/${folioId}/`)
      .then(r => { setFolio(r.data); forgetRecordedKey(`pay:${folioId}`, r.data.payments); })
      .catch((err) => showToast(apiErrorMessage(err, t('Failed to load folio')), false))
      .finally(() => setFetching(false));
  }, [folioId]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!folioId) { showToast(t('No folio selected'), false); return; }
    if (submittingRef.current || submitted) return;
    submittingRef.current = true;
    setErrors({});
    setLoading(true);
    try {
      const r = await sendOnce(`pay:${folioId}`, (key) =>
        api.post(`/api/v1/billing/folios/${folioId}/payments/`, { ...paymentBody(form), idempotency_key: key }));
      setSubmitted(true);
      showToast(r.data.replayed ? t('This payment was already recorded') : t('Payment recorded successfully'));
      setTimeout(() => router.push(`/billing/${folioId}`), 1200);
    } catch (e: any) {
      submittingRef.current = false;
      setErrors(fieldErrors(e?.response?.data));
      if (e?.response?.status === 409) setReload((n) => n + 1);   // another rate: show the new amount
      showToast(isDefiniteAnswer(e) ? apiErrorMessage(e, t('Payment failed')) : t(NO_ANSWER_TEXT), false);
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
          title={t('Record Payment')}
          subtitle={t('Apply a payment to folio')}
          crumbs={[
            { label: t('Billing'), href: '/billing' },
            ...(folioId ? [{ label: t('Folio {number}', { number: folio?.folio_number ?? folioId }), href: `/billing/${folioId}` }] : []),
          ]}
          actions={
            <button onClick={goBack} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> {t('Back')}
            </button>
          }
        />

        {!folioId ? (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm max-w-2xl">
            <EmptyState icon={DocumentTextIcon} title={t('No folio selected.')} text={t('Open a folio in Billing and use Add Payment.')} />
          </div>
        ) : fetching ? (
          <LoadingState />
        ) : (
          <form onSubmit={handleSubmit} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-6 max-w-2xl">

            {folio && (
              <div className="flex justify-between items-start bg-slate-50 rounded-xl px-4 py-3">
                <div>
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">{t('Folio')}</p>
                  <p className="font-semibold text-slate-900">{folio.folio_number}</p>
                  <p className="text-sm text-slate-500 mt-0.5">{`${folio.guest_name} · ${t('Room {number}', { number: folio.room_number })}`}</p>
                </div>
                <div className="text-right">
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">{t('Balance')}</p>
                  <p className={clsx(
                    'text-xl font-bold',
                    parseFloat(folio.amount_due) > 0 ? 'text-red-600' : 'text-emerald-600'
                  )}>
                    {formatMoney(folio.amount_due)}
                  </p>
                  {folio.second_currency && parseFloat(folio.amount_due) > 0 && (
                    <p className="text-xs text-slate-500 mt-0.5">
                      {formatMoney(folio.second_currency.balance, folio.second_currency.currency)} ({folio.second_currency.rate_text})
                    </p>
                  )}
                </div>
              </div>
            )}

            <PaymentFields folioId={folioId} form={form} errors={errors} reload={reload}
              onChange={(patch) => setForm((f) => ({ ...f, ...patch }))} />

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={goBack} className={btnSecondary}>
                {t('Cancel')}
              </button>
              <button type="submit" disabled={loading || submitted} className={btnPrimary}>
                {loading ? t('Processing...') : submitted ? t('Payment recorded') : t('Record Payment')}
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
    <Suspense fallback={<div className="p-8 text-center text-slate-400">{t('Loading...')}</div>}>
      <PaymentForm />
    </Suspense>
  );
}
