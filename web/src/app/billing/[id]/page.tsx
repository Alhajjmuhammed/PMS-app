'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { formatMoney } from '@/lib/format';
import FiscalReceipts from '@/components/FiscalReceipts';
import { apiErrorMessage } from '@/lib/apiErrors';
import { usePermissions } from '@/contexts/AuthContext';
import { parseLocalDate, hotelTime } from '@/lib/dates';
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
}
interface Payment {
  id: number;
  payment_method: string;
  amount: string;
  reference: string;
  card_last_four: string;
  payment_date: string;
  status: string;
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
  open_date: string;
  close_date: string | null;
  charges: Charge[];
  payments: Payment[];
}

const PAYMENT_METHODS: Record<string, string> = {
  CASH: 'Cash', CREDIT_CARD: 'Credit Card', DEBIT_CARD: 'Debit Card',
  BANK_TRANSFER: 'Bank Transfer', CITY_LEDGER: 'City Ledger',
  VOUCHER: 'Voucher', LOYALTY: 'Loyalty Points',
};

export default function FolioDetailPage() {
  const params = useParams();
  const router = useRouter();
  const { can } = usePermissions();
  const canCharge = can('billing.charge');
  const canPay = can('billing.payment');
  const canClose = can('billing.close');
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
  const [payForm, setPayForm] = useState({ amount: '', payment_method: 'CASH', reference_number: '' });
  const [savingPay, setSavingPay] = useState(false);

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

  const handleAddPayment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!payForm.amount) return;
    setSavingPay(true);
    try {
      await api.post(`/api/v1/billing/folios/${params.id}/payments/`, {
        amount: payForm.amount,
        payment_method: payForm.payment_method,
        reference_number: payForm.reference_number || '',
      });
      showToast('Payment recorded');
      setPayForm({ amount: '', payment_method: 'CASH', reference_number: '' });
      setShowPayForm(false);
      await load();
    } catch (e: any) {
      showToast(apiErrorMessage(e, 'Failed to record payment'), false);
    } finally {
      setSavingPay(false);
    }
  };

  const handleCloseFolio = () => {
    if (!folio) return;
    if (Number(folio.balance) > 0) {
      showToast(`Cannot close — outstanding balance ${formatMoney(folio.balance)}`, false);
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

  const balance = Number(folio.balance);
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
                {canClose && (
                  <button onClick={handleCloseFolio} className={btnSecondary}>
                    <LockClosedIcon className="w-4 h-4" /> Close Folio
                  </button>
                )}
                {canPay && (
                  <button onClick={() => setShowPayForm(true)} className={btnPrimary}>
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
          <StatCard label="Balance" value={`${formatMoney(balance)}`} tone={balance > 0 ? 'red' : 'green'} />
        </StatGrid>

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
                    <th className={clsx(thClass, 'text-right')}>Qty</th>
                    <th className={clsx(thClass, 'text-right')}>Amount</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {folio.charges.map(c => (
                    <tr key={c.id} className={trClass}>
                      <td className={clsx(tdClass, 'text-slate-400 text-xs')}>{c.charge_date}</td>
                      <td className={clsx(tdClass, 'text-slate-700')}>{c.description}</td>
                      <td className={clsx(tdClass, 'text-right text-slate-500')}>{Number(c.quantity)}</td>
                      <td className={clsx(tdClass, 'text-right font-medium text-slate-800')}>{formatMoney(c.amount)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t border-slate-200 bg-slate-50/60">
                    <td colSpan={3} className={clsx(tdClass, 'text-sm font-bold text-slate-700 text-right')}>Total Charges</td>
                    <td className={clsx(tdClass, 'text-right font-bold text-slate-900')}>{formatMoney(folio.total_charges)}</td>
                  </tr>
                </tfoot>
              </table>
            )}
          </TableCard>

          {/* Payments (1/3) */}
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100">
              <h2 className="font-semibold text-slate-800">Payments <span className="text-slate-400 text-sm font-normal">({folio.payments.length})</span></h2>
            </div>
            {folio.payments.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-sm">No payments recorded</div>
            ) : (
              <ul className="divide-y divide-slate-50">
                {folio.payments.map(p => (
                  <li key={p.id} className="px-5 py-3 flex items-center justify-between">
                    <div>
                      <p className="text-sm font-medium text-slate-800">{PAYMENT_METHODS[p.payment_method] ?? p.payment_method}</p>
                      <p className="text-xs text-slate-400">{format(hotelTime(p.payment_date), 'MMM d, yyyy HH:mm')}</p>
                      {p.reference && <p className="text-xs text-slate-400">Ref: {p.reference}</p>}
                    </div>
                    <span className="font-bold text-emerald-600">{formatMoney(p.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
            <div className="px-5 py-3 border-t border-slate-100 bg-slate-50/60 flex justify-between items-center">
              <span className="text-sm font-bold text-slate-700">Total Paid</span>
              <span className="font-bold text-emerald-600">{formatMoney(folio.total_payments)}</span>
            </div>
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
        subtitle={`Balance due: ${formatMoney(balance)}`}
        onSubmit={handleAddPayment}
        footer={<SlideOverActions onCancel={() => setShowPayForm(false)} saving={savingPay} saveLabel="Record Payment" />}
      >
        <FormSection title="Payment Details">
          <div>
            <label className={labelClass}>Amount *</label>
            <input type="number" min="0.01" step="0.01" placeholder={`Amount (balance: ${formatMoney(balance)})`}
              value={payForm.amount}
              onChange={e => setPayForm(f => ({ ...f, amount: e.target.value }))}
              className={inputClass} required />
          </div>
          <div>
            <label className={labelClass}>Payment Method</label>
            <select value={payForm.payment_method}
              onChange={e => setPayForm(f => ({ ...f, payment_method: e.target.value }))}
              className={inputClass}>
              {Object.entries(PAYMENT_METHODS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>
          <div>
            <label className={labelClass}>Reference # <span className="text-gray-400 font-normal">(optional)</span></label>
            <input placeholder="Reference # (optional)" value={payForm.reference_number}
              onChange={e => setPayForm(f => ({ ...f, reference_number: e.target.value }))}
              className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>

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
