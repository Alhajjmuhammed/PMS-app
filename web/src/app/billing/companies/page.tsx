'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { MONEY_METHODS, MOBILE_MONEY_METHODS, needsReference, referenceLabel } from '@/lib/payments';
import { forgetRecordedKey, isDefiniteAnswer, NO_ANSWER_TEXT, sendOnce } from '@/lib/requestKey';
import { usePermissions } from '@/contexts/AuthContext';
import { ArrowLeftIcon, BuildingOffice2Icon, PlusIcon } from '@heroicons/react/24/outline';
import {
  DetailSection, EmptyState, FormSection, LoadingState, PageHeader, SlideOver, SlideOverActions, StatCard, StatGrid,
  TableCard, Toast, btnPrimary, btnSecondary, inputClass, labelClass, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { t, tServer } from '@/lib/i18n';

interface Account {
  id: number;
  company_name: string;
  contact_person: string;
  phone: string;
  email: string;
  credit_limit: string | null;
  is_active: boolean;
  notes: string;
  billed: string;
  paid: string;
  owed: string;
  credit_left: string | null;
  can_take_bills: boolean;
  reason: string;
}

interface Bill {
  id: number; folio: number; folio_number: string; guest_name: string; amount: string; status: string;
  payment_date: string; refund_of: number | null;
}

interface Settlement {
  id: number; amount: string; method_label: string; reference: string; status: string; payment_date: string;
  received_by_name: string; voided_by_name: string; void_reason: string; idempotency_key: string | null;
}

interface AccountDetail extends Account { bills: Bill[]; settlements: Settlement[] }

const EMPTY_NEW = { name: '', contact_person: '', phone: '', email: '', credit_limit: '', notes: '' };
const EMPTY_PAY = { amount: '', payment_method: 'CASH', reference_number: '' };

const limitText = (limit: string | null) => (limit === null ? t('No limit') : formatMoney(limit));

export default function CompanyAccountsPage() {
  const { can } = usePermissions();
  const canEdit = can('guests.companies');
  const canPay = can('billing.payment');
  const canVoid = can('billing.void');
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [detail, setDetail] = useState<AccountDetail | null>(null);
  const [panel, setPanel] = useState<'none' | 'new' | 'edit' | 'pay' | 'void'>('none');
  const [form, setForm] = useState(EMPTY_NEW);
  const [active, setActive] = useState(true);
  const [pay, setPay] = useState(EMPTY_PAY);
  const [voiding, setVoiding] = useState<Settlement | null>(null);
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = useCallback(async () => {
    try {
      setAccounts((await api.get('/api/v1/billing/company-accounts/')).data);
    } catch (err) {
      setAccounts([]);
      showToast(apiErrorMessage(err, t('Failed to load the company accounts')), false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const showDetail = (data: AccountDetail) => {
    setDetail(data);
    forgetRecordedKey(`settle:${data.id}`, data.settlements);
  };

  const open = async (id: number) => {
    try {
      showDetail((await api.get(`/api/v1/billing/company-accounts/${id}/`)).data);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load the account')), false);
    }
  };

  const openPanel = (next: typeof panel) => { setError(''); setPanel(next); };
  const closePanel = () => setPanel('none');

  /** Send, show the changed account and close the panel; errors stay in the panel. */
  const submit = (send: () => Promise<{ data: any }>, message: (data: any) => string) => async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError('');
    try {
      const { data } = await send();
      showDetail(data);
      setPanel('none');
      showToast(message(data));
      load();
    } catch (err) {
      setError(isDefiniteAnswer(err) ? apiErrorMessage(err) : panel === 'pay' ? t(NO_ANSWER_TEXT) : apiErrorMessage(err));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  const limitOf = (text: string) => (text.trim() === '' ? null : text);

  const create = submit(
    () => api.post('/api/v1/billing/company-accounts/', { ...form, credit_limit: limitOf(form.credit_limit) }),
    () => t('Account opened'));
  const update = submit(
    () => api.patch(`/api/v1/billing/company-accounts/${detail!.id}/`, {
      credit_limit: limitOf(form.credit_limit), notes: form.notes, is_active: active,
    }),
    () => t('Account changed'));
  const settle = submit(
    () => sendOnce(`settle:${detail!.id}`, (key) =>
      api.post(`/api/v1/billing/company-accounts/${detail!.id}/settle/`, { ...pay, idempotency_key: key })),
    (data) => (data.replayed ? t('This payment was already recorded') : t('Payment recorded')));
  const voidSettlement = submit(
    () => api.post(`/api/v1/billing/company-settlements/${voiding!.id}/void/`, { reason }),
    () => t('Payment voided'));

  const set = (patch: Partial<typeof EMPTY_NEW>) => setForm((f) => ({ ...f, ...patch }));
  const errorBox = error && (
    <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">{error}</p>
  );

  const limitField = (
    <div>
      <label className={labelClass} htmlFor="acc-limit">{t('Credit limit')}</label>
      <input id="acc-limit" type="number" min="0" step="0.01" value={form.credit_limit} placeholder={t('No limit')}
        onChange={(e) => set({ credit_limit: e.target.value })} className={inputClass} />
      <p className="mt-1 text-xs text-slate-500">{t('The most the company may owe at one time. Leave empty for no limit.')}</p>
    </div>
  );
  const notesField = (
    <div>
      <label className={labelClass} htmlFor="acc-notes">{t('Notes')}</label>
      <textarea id="acc-notes" rows={3} value={form.notes} maxLength={1000}
        onChange={(e) => set({ notes: e.target.value })} className={inputClass} />
    </div>
  );

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />
        <PageHeader
          icon={BuildingOffice2Icon}
          title={t('Company Accounts')}
          crumbs={[{ label: t('Billing'), href: '/billing' }]}
          subtitle={t('Companies that pay for their guests later')}
          actions={<>
            <Link href="/billing" className={btnSecondary}><ArrowLeftIcon className="w-4 h-4" /> {t('Back')}</Link>
            {canEdit && (
              <button onClick={() => { setForm(EMPTY_NEW); openPanel('new'); }} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> {t('New Account')}
              </button>
            )}
          </>}
        />

        {accounts === null ? <LoadingState /> : (
          <>
            <StatGrid cols={3}>
              <StatCard label={t('Companies')} value={accounts.length} />
              <StatCard label={t('Owed to the hotel')} tone="red"
                value={formatMoney(accounts.reduce((sum, a) => sum + Number(a.owed), 0))} />
              <StatCard label={t('Paid so far')} tone="green"
                value={formatMoney(accounts.reduce((sum, a) => sum + Number(a.paid), 0))} />
            </StatGrid>
            <TableCard>
              {accounts.length === 0 ? (
                <EmptyState icon={BuildingOffice2Icon} title={t('No company accounts yet.')}
                  text={t('Open an account for a company before its guests can leave a bill to it.')} />
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className={theadRowClass}>
                      <th className={thClass}>{t('Company')}</th>
                      <th className={thClass}>{t('Contact')}</th>
                      <th className={clsx(thClass, 'text-right')}>{t('Credit limit')}</th>
                      <th className={clsx(thClass, 'text-right')}>{t('Owes')}</th>
                      <th className={thClass}>{t('Status')}</th>
                    </tr>
                  </thead>
                  <tbody className={tbodyClass}>
                    {accounts.map((a) => (
                      <tr key={a.id} className={trClass}>
                        <td className={tdClass}>
                          <button onClick={() => open(a.id)} className="font-semibold text-brand-600 hover:text-brand-700">
                            {a.company_name}
                          </button>
                        </td>
                        <td className={clsx(tdClass, 'text-slate-500')}>{[a.contact_person, a.phone].filter(Boolean).join(' · ') || '—'}</td>
                        <td className={clsx(tdClass, 'text-right text-slate-500')}>{limitText(a.credit_limit)}</td>
                        <td className={clsx(tdClass, 'text-right font-semibold', Number(a.owed) > 0 ? 'text-red-600' : 'text-slate-700')}>{formatMoney(a.owed)}</td>
                        <td className={clsx(tdClass, 'text-xs', a.can_take_bills ? 'text-emerald-600' : 'text-amber-700')}>
                          {a.can_take_bills ? t('Can take bills') : tServer(a.reason)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </TableCard>
          </>
        )}
      </div>

      {/* ── One account ── */}
      <SlideOver open={!!detail && panel === 'none'} onClose={() => setDetail(null)} icon={BuildingOffice2Icon} wide
        title={detail?.company_name} subtitle={detail?.can_take_bills ? t('Can take bills') : tServer(detail?.reason ?? '')}
        footer={detail && <>
          {canEdit && (
            <button className={btnSecondary} onClick={() => {
              setForm({ ...EMPTY_NEW, credit_limit: detail.credit_limit ?? '', notes: detail.notes });
              setActive(detail.is_active);
              openPanel('edit');
            }}>{t('Edit')}</button>
          )}
          {canPay && Number(detail.owed) > 0 && (
            <button className={btnPrimary} onClick={() => { setPay(EMPTY_PAY); openPanel('pay'); }}>{t('Record Payment')}</button>
          )}
        </>}>
        {detail && <>
          <DetailSection title={t('Account')} rows={[
            [t('Owes now'), formatMoney(detail.owed)],
            [t('Credit limit'), limitText(detail.credit_limit)],
            ...(detail.credit_left !== null ? [[t('Can still take'), formatMoney(detail.credit_left)] as [string, string]] : []),
            [t('Contact'), detail.contact_person], [t('Phone'), detail.phone], [t('Email'), detail.email], [t('Notes'), detail.notes],
          ]} />
          <section>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Bills left to the company')}</p>
            <ul className="bg-slate-50 rounded-xl divide-y divide-slate-100">
              {detail.bills.length === 0 && <li className="px-4 py-2.5 text-xs text-slate-500">{t('None')}</li>}
              {detail.bills.map((b) => (
                <li key={b.id} className={clsx('flex justify-between gap-4 px-4 py-2.5 text-xs', b.status === 'VOIDED' && 'line-through text-slate-400')}>
                  <span>
                    <Link href={`/billing/${b.folio}`} className="font-semibold text-brand-600">{b.folio_number}</Link>
                    {' · '}{b.guest_name} · {showDate(hotelTime(b.payment_date))}{b.refund_of ? ` · ${t('taken back')}` : ''}
                  </span>
                  <span className="font-semibold">{formatMoney(b.amount)}</span>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Payments by the company')}</p>
            <ul className="bg-slate-50 rounded-xl divide-y divide-slate-100">
              {detail.settlements.length === 0 && <li className="px-4 py-2.5 text-xs text-slate-500">{t('None')}</li>}
              {detail.settlements.map((s) => (
                <li key={s.id} className="flex justify-between gap-4 px-4 py-2.5 text-xs">
                  <span className={clsx(s.status === 'VOIDED' && 'text-slate-400')}>
                    <span className={clsx(s.status === 'VOIDED' && 'line-through')}>
                      {showDate(hotelTime(s.payment_date))} · {t(s.method_label)}{s.reference ? ` · ${t('Ref: {reference}', { reference: s.reference })}` : ''}
                    </span>
                    {s.status === 'VOIDED' && <span className="block text-red-600">{t('Voided by {name}: {reason}', { name: s.voided_by_name, reason: s.void_reason })}</span>}
                  </span>
                  <span className="text-right">
                    <span className={clsx('font-semibold', s.status === 'VOIDED' ? 'line-through text-slate-400' : 'text-emerald-600')}>{formatMoney(s.amount)}</span>
                    {canVoid && s.status === 'COMPLETED' && (
                      <button onClick={() => { setVoiding(s); setReason(''); openPanel('void'); }}
                        className="block ml-auto mt-1 font-semibold text-red-600 hover:text-red-700">{t('Void')}</button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </>}
      </SlideOver>

      {/* ── New account ── */}
      <SlideOver open={panel === 'new'} onClose={closePanel} icon={BuildingOffice2Icon} title={t('New Company Account')}
        onSubmit={create} footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Open Account')} />}>
        {errorBox}
        <FormSection title={t('Company')}>
          <div>
            <label className={labelClass} htmlFor="acc-name">{t('Company name *')}</label>
            <input id="acc-name" required maxLength={200} value={form.name} onChange={(e) => set({ name: e.target.value })} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="acc-contact">{t('Contact person')}</label>
            <input id="acc-contact" maxLength={100} value={form.contact_person} onChange={(e) => set({ contact_person: e.target.value })} className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass} htmlFor="acc-phone">{t('Phone')}</label>
              <input id="acc-phone" maxLength={20} value={form.phone} onChange={(e) => set({ phone: e.target.value })} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="acc-email">{t('Email')}</label>
              <input id="acc-email" type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} className={inputClass} />
            </div>
          </div>
        </FormSection>
        <FormSection title={t('Account')}>{limitField}{notesField}</FormSection>
      </SlideOver>

      {/* ── Edit ── */}
      <SlideOver open={panel === 'edit' && !!detail} onClose={closePanel} icon={BuildingOffice2Icon} title={detail?.company_name}
        onSubmit={update} footer={<SlideOverActions onCancel={closePanel} saving={saving} />}>
        {errorBox}
        <FormSection title={t('Account')}>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
            {t('Guests may leave bills to this company')}
          </label>
          {limitField}{notesField}
        </FormSection>
      </SlideOver>

      {/* ── The company pays ── */}
      <SlideOver open={panel === 'pay' && !!detail} onClose={closePanel} icon={BuildingOffice2Icon} title={t('Record Payment')}
        subtitle={detail ? t('{company} owes {amount}', { company: detail.company_name, amount: formatMoney(detail.owed) }) : undefined}
        onSubmit={settle} footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Record Payment')} />}>
        {errorBox}
        <FormSection title={t('Payment Details')}>
          <div>
            <label className={labelClass} htmlFor="set-amount">{t('Amount received *')}</label>
            <input id="set-amount" type="number" min="0.01" step="0.01" max={detail?.owed} required value={pay.amount}
              onChange={(e) => setPay((p) => ({ ...p, amount: e.target.value }))} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="set-method">{t('Payment Method')}</label>
            <select id="set-method" value={pay.payment_method} className={inputClass}
              onChange={(e) => setPay((p) => ({ ...p, payment_method: e.target.value }))}>
              {MONEY_METHODS.map((m) => <option key={m.value} value={m.value}>{t(m.label)}</option>)}
            </select>
            {MOBILE_MONEY_METHODS.includes(pay.payment_method) && (
              <p className="mt-1 text-xs text-slate-500">{t("Record money you have already received on the hotel's number.")}</p>
            )}
          </div>
          <div>
            <label className={labelClass} htmlFor="set-reference">
              {referenceLabel(pay.payment_method)}{needsReference(pay.payment_method) ? ' *' : ` ${t('(optional)')}`}
            </label>
            <input id="set-reference" maxLength={100} required={needsReference(pay.payment_method)} value={pay.reference_number}
              onChange={(e) => setPay((p) => ({ ...p, reference_number: e.target.value }))} className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>

      {/* ── Void a payment of the company ── */}
      <SlideOver open={panel === 'void' && !!voiding} onClose={closePanel} icon={BuildingOffice2Icon} title={t('Void Payment')}
        subtitle={voiding ? `${t(voiding.method_label)} · ${formatMoney(voiding.amount)}` : undefined}
        onSubmit={voidSettlement} footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Void Payment')} />}>
        {errorBox}
        <p className="text-sm text-slate-600">{t('Use this for a payment that was recorded by mistake. The company then owes the amount again.')}</p>
        <FormSection title={t('Details')}>
          <div>
            <label className={labelClass} htmlFor="set-reason">{t('Reason *')}</label>
            <textarea id="set-reason" required rows={3} maxLength={255} value={reason}
              onChange={(e) => setReason(e.target.value)} className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}
