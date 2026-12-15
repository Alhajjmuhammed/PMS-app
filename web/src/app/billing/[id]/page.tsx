'use client';

import { useEffect, useRef, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { formatMoney } from '@/lib/format';
import FiscalReceipts from '@/components/FiscalReceipts';
import { apiErrorMessage } from '@/lib/apiErrors';
import { usePermissions } from '@/contexts/AuthContext';
import { hotelTime, parseLocalDate } from '@/lib/dates';
import { isRefund, isVoided, type FolioDiscount, type FolioPayment } from '@/lib/payments';
import type { SecondCurrency } from '@/lib/secondCurrency';
import { forgetRecordedKey, isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '@/lib/requestKey';
import PaymentFields, { EMPTY_PAYMENT, paymentBody } from '@/components/billing/PaymentFields';
import FolioCorrections, { type Correction } from '@/components/billing/FolioCorrections';
import { format } from 'date-fns';
import clsx from 'clsx';
import {
  CreditCardIcon, DocumentArrowDownIcon, ArrowLeftIcon, DocumentTextIcon, PlusIcon,
  ReceiptPercentIcon, LockClosedIcon, PrinterIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
  thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';

interface Charge {
  id: number;
  charge_code: number;
  charge_code_name: string;
  description: string;
  quantity: string;
  unit_price: string;
  amount: string;
  charge_date: string;
  discount: number | null;
  /** Only on charges of a connected restaurant. */
  restaurant?: { note: string; taken_back: boolean; reason: string };
}
interface Folio {
  id: number;
  folio_number: string;
  folio_type: string;
  status: string;
  guest_name: string;
  room_number: string;
  total_charges: string;
  total_taxes: string;
  total_payments: string;
  balance: string;
  amount_due: string;
  second_currency: SecondCurrency | null;
  open_date: string;
  close_date: string | null;
  charges: Charge[];
  payments: FolioPayment[];
  discounts: FolioDiscount[];
  left_unpaid: { amount: string; reason: string; allowed_by: string | null; date: string } | null;
}

export default function FolioDetailPage() {
  const params = useParams();
  const router = useRouter();
  const { can } = usePermissions();
  const canCharge = can('billing.charge');
  const canPay = can('billing.payment');
  const canClose = can('billing.close');
  const canVoid = can('billing.void');
  const canRefund = can('billing.refund');
  const canDiscount = can('billing.discount');
  const [folio, setFolio] = useState<Folio | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  // Add Charge state
  const [showChargeForm, setShowChargeForm] = useState(false);
  const [chargeCodes, setChargeCodes] = useState<any[]>([]);
  const [chargeForm, setChargeForm] = useState({ charge_code_id: '', description: '', quantity: '1', unit_price: '' });
  const [savingCharge, setSavingCharge] = useState(false);

  // Add Payment state
  const [showPayForm, setShowPayForm] = useState(false);
  const [payForm, setPayForm] = useState(EMPTY_PAYMENT);
  const [savingPay, setSavingPay] = useState(false);
  const [payError, setPayError] = useState('');
  const [payReload, setPayReload] = useState(0);
  const payingRef = useRef(false);

  // Void, refund, discount
  const [correction, setCorrection] = useState<Correction | null>(null);

  // Close folio confirm
  const [confirmClose, setConfirmClose] = useState(false);
  const [closing, setClosing] = useState(false);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = async () => {
    try {
      setLoading(true);
      const resp = await api.get(`/api/v1/billing/folios/${params.id}/`);
      setFolio(resp.data);
      // an earlier try was recorded although its answer got lost
      forgetRecordedKey(`pay:${params.id}`, resp.data.payments);
      forgetRecordedKey(`discount:${params.id}`, resp.data.discounts);
      for (const p of resp.data.payments ?? []) {
        if (p.refund_of) forgetRecordedKey(`refund:${p.refund_of}`, [p]);
      }
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to load folio'), false);
    } finally {
      setLoading(false);
    }
  };

  const loadCodes = async () => {
    try {
      const resp = await api.get('/api/v1/billing/charge-codes/');
      setChargeCodes(resp.data.results ?? resp.data);
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to load charge codes'), false);
    }
  };

  useEffect(() => {
    // charge codes are only needed (and loaded) by people who can post charges
    if (params.id) { load(); if (canCharge) loadCodes(); }
    // ?pay=1 (from check-out) opens the payment form
    if (canPay && new URLSearchParams(window.location.search).get('pay') === '1') setShowPayForm(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  const handleAddCharge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chargeForm.charge_code_id || !chargeForm.unit_price) return;
    setSavingCharge(true);
    try {
      await api.post(`/api/v1/billing/folios/${params.id}/add-charge/`, {
        charge_code_id: parseInt(chargeForm.charge_code_id),
        description: chargeForm.description || undefined,
        quantity: parseInt(chargeForm.quantity),
        unit_price: chargeForm.unit_price,
      });
      showToast('Charge added');
      setChargeForm({ charge_code_id: '', description: '', quantity: '1', unit_price: '' });
      setShowChargeForm(false);
      await load();
    } catch (e: any) {
      showToast(apiErrorMessage(e, 'Failed to add charge'), false);
    } finally {
      setSavingCharge(false);
    }
  };

  const openPayForm = () => { setPayForm(EMPTY_PAYMENT); setPayError(''); setShowPayForm(true); };

  const handleAddPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!payForm.amount || payingRef.current) return;
    payingRef.current = true;
    setSavingPay(true);
    setPayError('');
    try {
      const resp = await sendOnce(`pay:${params.id}`, (key) =>
        api.post(`/api/v1/billing/folios/${params.id}/payments/`, { ...paymentBody(payForm), idempotency_key: key }));
      showToast(resp.data.replayed ? 'This payment was already recorded' : 'Payment recorded');
      setShowPayForm(false);
      setPayForm(EMPTY_PAYMENT);
      await load();
    } catch (err: any) {
      if (isDefiniteAnswer(err)) {
        setPayError(apiErrorMessage(err, 'Failed to record payment'));
        if (err.response.status === 409) { setPayReload((n) => n + 1); load(); }
      } else {
        setPayError(NO_ANSWER_TEXT);
      }
    } finally {
      payingRef.current = false;
      setSavingPay(false);
    }
  };

  // without a leftover too small to pay
  const balance = Number(folio?.amount_due ?? folio?.balance ?? 0);
  const second = folio?.second_currency;

  const handleCloseFolio = () => {
    if (!folio) return;
    if (balance > 0) {
      showToast(`Cannot close — outstanding balance ${formatMoney(balance)}`, false);
      return;
    }
    if (balance < 0) {
      showToast(`The hotel owes the guest ${formatMoney(-balance)}. Refund it first.`, false);
      return;
    }
    setConfirmClose(true);
  };

  const doCloseFolio = async () => {
    setClosing(true);
    try {
      await api.post(`/api/v1/billing/folios/${params.id}/close/`);
      showToast('Folio closed');
      setConfirmClose(false);
      await load();
    } catch (e: any) {
      showToast(apiErrorMessage(e, 'Failed to close folio'), false);
      setConfirmClose(false);
    } finally {
      setClosing(false);
    }
  };

  const handleExport = async () => {
    try {
      const resp = await api.get(`/api/v1/billing/folios/${params.id}/export/`, {
        responseType: 'blob',
      });
      const url = URL.createObjectURL(new Blob([resp.data], { type: 'application/pdf' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `folio-${folio?.folio_number ?? params.id}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      // a blob response carries the server's JSON error as a Blob
      let msg = apiErrorMessage(err, 'Export failed');
      const data = err?.response?.data;
      if (data instanceof Blob) {
        try { msg = apiErrorMessage({ response: { ...err.response, data: JSON.parse(await data.text()) } }, 'Export failed'); } catch {}
      }
      showToast(msg, false);
    }
  };

  if (loading) return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <LoadingState />
      </div>
    </Layout>
  );

  if (!folio) return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />
        <EmptyState
          icon={DocumentTextIcon}
          title="Folio not found."
          action={<button onClick={() => router.push('/billing')} className={btnSecondary}><ArrowLeftIcon className="w-4 h-4" /> Back to Billing</button>}
        />
      </div>
    </Layout>
  );

  const isClosed = folio.status === 'CLOSED';

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={DocumentTextIcon}
          title={folio.folio_number}
          crumbs={[{ label: 'Billing', href: '/billing' }]}
          subtitle={<>
            <span className={clsx('inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold border mr-2 align-middle',
              isClosed ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-blue-50 text-blue-700 border-blue-200')}>
              {folio.status}
            </span>
            {folio.guest_name}{folio.room_number ? ` · Room ${folio.room_number}` : ''} · Opened {format(parseLocalDate(folio.open_date), 'MMM d, yyyy')}
          </>}
          actions={<>
            <button onClick={() => router.push('/billing')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> Back
            </button>
            <button onClick={() => router.push(`/billing/${params.id}/invoice`)} className={btnSecondary}>
              <PrinterIcon className="w-4 h-4" /> Invoice
            </button>
            <button onClick={handleExport} className={btnSecondary}>
              <DocumentArrowDownIcon className="w-4 h-4" /> Export PDF
            </button>
            {!isClosed && (
              <>
                {canCharge && (
                  <button onClick={() => setShowChargeForm(true)} className={btnSecondary}>
                    <PlusIcon className="w-4 h-4" /> Add Charge
                  </button>
                )}
                {canDiscount && folio.charges.length > 0 && (
                  <button onClick={() => setCorrection({ kind: 'discount' })} className={btnSecondary}>
                    <ReceiptPercentIcon className="w-4 h-4" /> Give Discount
                  </button>
                )}
                {canClose && (
                  <button onClick={handleCloseFolio} className={btnSecondary}>
                    <LockClosedIcon className="w-4 h-4" /> Close Folio
                  </button>
                )}
                {canPay && (
                  <button onClick={openPayForm} className={btnPrimary}>
                    <CreditCardIcon className="w-4 h-4" /> Add Payment
                  </button>
                )}
              </>
            )}
          </>}
        />

        {/* Balance summary */}
        <StatGrid>
          <StatCard label="Charges" value={`${formatMoney(folio.total_charges)}`} />
          <StatCard label="Taxes" value={`${formatMoney(folio.total_taxes)}`} />
          <StatCard label="Payments" value={`${formatMoney(folio.total_payments)}`} tone="green" />
          <StatCard label="Balance" value={`${formatMoney(balance)}`} tone={balance > 0 ? 'red' : balance < 0 ? 'amber' : 'green'}
            hint={balance < 0 ? 'The hotel owes this to the guest'
              : second && balance > 0 ? `${formatMoney(second.balance, second.currency)} (${second.rate_text})` : undefined} />
        </StatGrid>

        {folio.left_unpaid && (
          <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-xl px-4 py-3">
            The guest was checked out on {format(hotelTime(folio.left_unpaid.date), 'MMM d, yyyy')} with{' '}
            <span className="font-semibold">{formatMoney(folio.left_unpaid.amount)}</span> unpaid
            {folio.left_unpaid.allowed_by ? `, allowed by ${folio.left_unpaid.allowed_by}` : ''}. Reason: {folio.left_unpaid.reason}
          </p>
        )}

        {/* Two-column: charges + payments */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">

          {/* Charges (2/3) */}
          <TableCard className="lg:col-span-2">
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Charges <span className="text-slate-400 text-sm font-normal">({folio.charges.length})</span></h2>
            </div>
            {folio.charges.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-sm">No charges posted yet</div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Date</th>
                    <th className={thClass}>Description</th>
                    <th className={clsx(thClass, 'text-right max-sm:hidden')}>Qty</th>
                    <th className={clsx(thClass, 'text-right')}>Amount</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {folio.charges.map(c => (
                    <tr key={c.id} className={trClass}>
                      <td className={clsx(tdClass, 'text-slate-400 text-xs')}>{c.charge_date}</td>
                      <td className={clsx(tdClass, c.discount ? 'text-amber-700' : 'text-slate-700')}>
                        <span className={c.restaurant?.taken_back ? 'line-through' : undefined}>{c.description}</span>
                        {c.restaurant && <span className="block text-xs text-slate-500">{c.restaurant.taken_back ? `Taken back${c.restaurant.reason ? `: ${c.restaurant.reason}` : ''}` : c.restaurant.note}</span>}
                        {Number(c.quantity) !== 1 && <span className="sm:hidden"> × {Number(c.quantity)}</span>}
                      </td>
                      <td className={clsx(tdClass, 'text-right text-slate-500 max-sm:hidden')}>{Number(c.quantity)}</td>
                      <td className={clsx(tdClass, 'text-right font-medium text-slate-800 whitespace-nowrap')}>{formatMoney(c.amount)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t border-slate-200 bg-slate-50/60">
                    <td className="max-sm:hidden" />
                    <td colSpan={2} className={clsx(tdClass, 'text-sm font-bold text-slate-700 text-right')}>Total Charges</td>
                    <td className={clsx(tdClass, 'text-right font-bold text-slate-900')}>{formatMoney(folio.total_charges)}</td>
                  </tr>
                </tfoot>
              </table>
            )}
          </TableCard>

          {/* Payments and discounts (1/3) */}
          <div className="space-y-5">
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Payments <span className="text-slate-400 text-sm font-normal">({folio.payments.length})</span></h2>
            </div>
            {folio.payments.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-sm">No payments recorded</div>
            ) : (
              <ul className="divide-y divide-slate-50">
                {folio.payments.map(p => {
                  const voided = isVoided(p);
                  const refund = isRefund(p);
                  return (
                    <li key={p.id} className="px-5 py-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className={clsx('text-sm font-medium', voided ? 'text-slate-400 line-through' : 'text-slate-800')}>
                            {refund ? 'Refund · ' : ''}{p.method_label}{p.company_name ? ` · ${p.company_name}` : ''}
                          </p>
                          <p className="text-xs text-slate-400">
                            {format(hotelTime(p.payment_date), 'MMM d, yyyy HH:mm')}{p.received_by_name ? ` · ${p.received_by_name}` : ''}
                          </p>
                          {p.received && (
                            <p className="text-xs text-slate-500">
                              {refund ? 'Given back' : 'Received'} {formatMoney(Math.abs(Number(p.received.amount)), p.received.currency)} ({p.received.rate_text})
                            </p>
                          )}
                          {p.reference && <p className="text-xs text-slate-400 break-all">Ref: {p.reference}</p>}
                          {p.loyalty_points !== 0 && <p className="text-xs text-slate-400">{Math.abs(p.loyalty_points)} points</p>}
                          {refund && p.refund_reason && <p className="text-xs text-slate-500">Reason: {p.refund_reason}</p>}
                          {voided && (
                            <p className="text-xs text-red-600">
                              Voided{p.voided_by_name ? ` by ${p.voided_by_name}` : ''}: {p.void_reason}
                            </p>
                          )}
                        </div>
                        <span className={clsx('font-bold whitespace-nowrap',
                          voided ? 'text-slate-400 line-through' : refund ? 'text-red-600' : 'text-emerald-600')}>
                          {formatMoney(p.amount)}
                        </span>
                      </div>
                      {p.status === 'COMPLETED' && (
                        <div className="flex gap-3 mt-1">
                          {canRefund && Number(p.refundable_amount) > 0 && (
                            <button onClick={() => setCorrection({ kind: 'refund', payment: p })}
                              className="text-xs font-semibold text-brand-600 hover:text-brand-700">Refund</button>
                          )}
                          {canVoid && (refund || Number(p.refundable_amount) === Number(p.amount)) && (
                            <button onClick={() => setCorrection({ kind: 'void', payment: p })}
                              className="text-xs font-semibold text-red-600 hover:text-red-700">Void</button>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            <div className="px-5 py-3 border-t border-slate-100 bg-slate-50/60 flex justify-between items-center">
              <span className="text-sm font-bold text-slate-700">Total Paid</span>
              <span className="font-bold text-emerald-600">{formatMoney(folio.total_payments)}</span>
            </div>
          </div>

          {folio.discounts.length > 0 && (
            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-100">
                <h2 className="font-semibold text-slate-800">Discounts <span className="text-slate-400 text-sm font-normal">({folio.discounts.length})</span></h2>
              </div>
              <ul className="divide-y divide-slate-50">
                {folio.discounts.map(d => (
                  <li key={d.id} className="px-5 py-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className={clsx('text-sm font-medium', d.cancelled_at ? 'text-slate-400 line-through' : 'text-slate-800')}>
                          {d.discount_type === 'PERCENT' ? `${Number(d.value)}%` : 'Amount'} · {d.reason}
                        </p>
                        <p className="text-xs text-slate-400">{format(hotelTime(d.created_at), 'MMM d, yyyy HH:mm')} · {d.created_by_name}</p>
                        {d.cancelled_at && <p className="text-xs text-red-600">Cancelled by {d.cancelled_by_name}: {d.cancel_reason}</p>}
                      </div>
                      <span className={clsx('font-bold whitespace-nowrap', d.cancelled_at ? 'text-slate-400 line-through' : 'text-amber-600')}>
                        {formatMoney(-(Number(d.amount) + Number(d.tax_amount)))}
                      </span>
                    </div>
                    {canDiscount && !d.cancelled_at && (
                      <button onClick={() => setCorrection({ kind: 'cancel-discount', discount: d })}
                        className="mt-1 text-xs font-semibold text-red-600 hover:text-red-700">Cancel discount</button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          </div>

        </div>

        <FiscalReceipts folioId={folio.id} />

      </div>

      {/* ── Add Charge slide-over ── */}
      <SlideOver
        open={showChargeForm}
        onClose={() => setShowChargeForm(false)}
        icon={ReceiptPercentIcon}
        title="Add Charge"
        subtitle={`Post a charge to ${folio.folio_number}`}
        onSubmit={handleAddCharge}
        footer={<SlideOverActions onCancel={() => setShowChargeForm(false)} saving={savingCharge} saveLabel="Add Charge" />}
      >
        <FormSection title="Charge Details">
          <div>
            <label className={labelClass}>Charge Code *</label>
            <select value={chargeForm.charge_code_id}
              onChange={e => setChargeForm(f => ({ ...f, charge_code_id: e.target.value }))}
              className={inputClass}
              required>
              <option value="">Charge Code…</option>
              {chargeCodes.map(c => <option key={c.id} value={c.id}>{c.code} — {c.name}</option>)}
            </select>
          </div>
          <div>
            <label className={labelClass}>Description <span className="text-gray-400 font-normal">(optional)</span></label>
            <input placeholder="Description (optional)" value={chargeForm.description}
              onChange={e => setChargeForm(f => ({ ...f, description: e.target.value }))}
              className={inputClass} />
          </div>
        </FormSection>
        <FormSection title="Amount">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Quantity *</label>
              <input type="number" min="1" placeholder="Qty" value={chargeForm.quantity}
                onChange={e => setChargeForm(f => ({ ...f, quantity: e.target.value }))}
                className={inputClass} required />
            </div>
            <div>
              <label className={labelClass}>Unit Price *</label>
              <input type="number" min="0" step="0.01" placeholder="Unit Price" value={chargeForm.unit_price}
                onChange={e => setChargeForm(f => ({ ...f, unit_price: e.target.value }))}
                className={inputClass} required />
            </div>
          </div>
        </FormSection>
      </SlideOver>

      {/* ── Add Payment slide-over ── */}
      <SlideOver
        open={showPayForm}
        onClose={() => setShowPayForm(false)}
        icon={CreditCardIcon}
        title="Record Payment"
        subtitle={`Balance due: ${formatMoney(balance)}${second && balance > 0 ? ` or ${formatMoney(second.balance, second.currency)}` : ''}`}
        onSubmit={handleAddPayment}
        footer={<SlideOverActions onCancel={() => setShowPayForm(false)} saving={savingPay} saveLabel="Record Payment" />}
      >
        {payError && <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">{payError}</p>}
        <PaymentFields folioId={folio.id} form={payForm} reload={payReload} onChange={(patch) => setPayForm((f) => ({ ...f, ...patch }))} />
      </SlideOver>

      {/* ── Void, refund, discount ── */}
      {correction && (
        <FolioCorrections
          key={`${correction.kind}-${'payment' in correction ? correction.payment.id : 'discount' in correction ? correction.discount.id : ''}`}
          folioId={folio.id}
          correction={correction}
          onClose={() => setCorrection(null)}
          onDone={(changed, message) => { setFolio(changed); setCorrection(null); showToast(message); }}
        />
      )}

      {/* ── Close folio confirm ── */}
      <ConfirmDialog
        open={confirmClose}
        title="Close Folio"
        message={<>Close folio <span className="font-semibold text-slate-700">{folio.folio_number}</span>? This cannot be undone.</>}
        confirmLabel="Close Folio"
        danger={false}
        busy={closing}
        onConfirm={doCloseFolio}
        onCancel={() => setConfirmClose(false)}
      />
    </Layout>
  );
}
