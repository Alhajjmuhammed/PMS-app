'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney } from '@/lib/format';
import { reservationService, type CheckOutBill } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { ArrowLeftCircleIcon } from '@heroicons/react/24/outline';
import { DetailSection, FormSection, SlideOver, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { t, tServer } from '@/lib/i18n';
import { parseLocalDate, showDate } from '@/lib/dates';

/** Check a guest out: shows what is still open, and lets only those who may allow it leave a debt. */
export default function CheckOutPanel({ reservationId, guestName, onClose, onDone }: {
  reservationId: number;
  guestName: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const router = useRouter();
  const { can } = usePermissions();
  const [bill, setBill] = useState<CheckOutBill | null>(null);
  const [allowing, setAllowing] = useState(false);
  const [reason, setReason] = useState('');
  // The answer of the restaurants the person has checked; a new answer asks again
  const [checkedFor, setCheckedFor] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setError('');
    try {
      setBill(await reservationService.checkOutBill(reservationId));
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to load the bill')));
    }
  }, [reservationId]);
  useEffect(() => { load(); }, [load]);

  const owes = !!bill && Number(bill.amount) > 0;
  const orders = bill?.open_orders ?? [];
  const blocked = owes || orders.length > 0;
  const restaurants = bill?.restaurants ?? [];
  const restaurantState = JSON.stringify(restaurants);
  const unchecked = restaurants.length > 0 && checkedFor !== restaurantState;

  const checkOut = async () => {
    setSaving(true);
    setError('');
    try {
      const r = await reservationService.checkOut(reservationId, {
        ...(allowing ? { allow_unpaid: true, reason } : {}),
        ...(restaurants.length > 0 ? { restaurant_checked: true } : {}),
      });
      onDone([
        t('Guest checked out successfully'), ...(r.points_earned ? [t('Loyalty points earned: {points}', { points: r.points_earned })] : []),
        ...(r.warnings?.length ? [tServer(r.warnings[0].message)] : []),
      ].join('. '));
    } catch (err: any) {
      setError(apiErrorMessage(err, t('Failed to check out')));
      // something was added to the bill meanwhile: show the new figures
      if (err?.response?.status === 409) setBill((b) => (b ? { ...b, ...err.response.data } : b));
    } finally {
      setSaving(false);
    }
  };

  // The nights that are not on the folio yet are put there first, so the whole bill can be paid.
  const takePayment = async () => {
    setSaving(true);
    setError('');
    try {
      const r = await reservationService.prepareCheckOut(reservationId);
      router.push(`/billing/${r.folio_id}?pay=1`);
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to open the folio')));
      setSaving(false);
    }
  };

  return (
    <SlideOver open onClose={onClose} icon={ArrowLeftCircleIcon} title={t('Check Out Guest')} subtitle={guestName}
      footer={bill && <>
        <button type="button" onClick={onClose} className={btnSecondary}>{t('Cancel')}</button>
        {owes && !allowing && can('billing.payment') && (
          <button type="button" onClick={takePayment} disabled={saving} className={btnPrimary}>{t('Take Payment')}</button>
        )}
        {blocked && bill.can_allow_unpaid && !allowing && (
          <button type="button" onClick={() => setAllowing(true)} className={btnSecondary}>{t('Check Out Unpaid')}</button>
        )}
        {(!blocked || allowing) && (
          <button type="button" onClick={checkOut} disabled={saving || unchecked || (allowing && !reason.trim())} className={btnPrimary}>
            {saving ? t('Checking out…') : allowing ? t('Allow and Check Out') : t('Check Out')}
          </button>
        )}
      </>}>
      {error && (
        <p className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">
          {error} {!bill && <button onClick={load} className="font-semibold underline">{t('Try again')}</button>}
        </p>
      )}
      {!bill && !error && <p className="text-sm text-slate-500">{t('Loading the bill…')}</p>}
      {bill && <>
        {bill.billing && (
          <DetailSection title={t('Bill')} rows={[
            [t('Still to pay'), <span key="due" className={owes ? 'text-red-600' : 'text-emerald-600'}>{formatMoney(bill.amount)}</span>],
            ...(owes && bill.second_currency ? [[
              t('In {currency}', { currency: bill.second_currency.currency }),
              `${formatMoney(bill.second_currency.balance, bill.second_currency.currency)} (${bill.second_currency.rate_text})`,
            ] as [string, string]] : []),
            ...bill.folios.map((f) => [t('Folio {number}', { number: f.folio_number }), formatMoney(f.balance)] as [string, string]),
          ]} />
        )}
        {bill.unposted_nights.length > 0 && (
          <DetailSection title={t('Nights not charged yet (counted above)')}
            rows={bill.unposted_nights.map((n) => [`${showDate(parseLocalDate(n.date))}${n.room ? ` · ${t('Room {number}', { number: n.room })}` : ''}`, formatMoney(n.amount)] as [string, string])} />
        )}
        {orders.length > 0 && (
          <>
            <DetailSection title={t('Restaurant orders not on the bill')}
              rows={orders.map((o) => [`${o.outlet} · ${o.order_number}`, formatMoney(o.total)] as [string, string])} />
            <p className="text-sm text-amber-700">{t('Post these orders to the room or have them paid before the guest leaves.')}</p>
          </>
        )}
        {restaurants.length > 0 && (
          <div className="space-y-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            {restaurants.map((r, n) => (
              <div key={n}>
                <p className="font-semibold">{r.restaurant}</p>
                {!r.asked && <p>{t('Could not check the restaurant. Ask them before the guest leaves.')}</p>}
                {r.orders.length > 0 && <p>{t('Open orders that are not paid')}</p>}
                {r.orders.map((o) => (
                  <p key={o.number} className="flex justify-between gap-3"><span className="break-all">{o.number}</span><span className="whitespace-nowrap">{formatMoney(o.total, r.currency)}</span></p>
                ))}
                {r.pending.length > 0 && <p>{t('Charges on their way to this bill')}</p>}
                {r.pending.map((x, i) => <p key={i} className="text-right">{formatMoney(x.amount, x.currency || r.currency)}</p>)}
              </div>
            ))}
            <label className="flex cursor-pointer items-start gap-2 font-medium">
              <input type="checkbox" checked={!unchecked} onChange={(e) => setCheckedFor(e.target.checked ? restaurantState : '')}
                className="mt-0.5 h-4 w-4 rounded border-amber-400 text-brand-600 focus:ring-brand-400" />
              {t('I checked with the restaurant. The guest may leave.')}
            </label>
          </div>
        )}
        {Number(bill.credit) > 0 && (
          <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-4 py-3">
            {t('The hotel owes the guest {amount}. Refund it before the guest leaves, or the folio stays open until it is refunded.', { amount: formatMoney(bill.credit) })}
          </p>
        )}
        {!blocked && <p className="text-sm text-slate-600">{t('Nothing is left to pay. The room will be marked dirty for housekeeping.')}</p>}
        {owes && !can('billing.payment') && (
          <p className="text-sm text-slate-600">
            {t('Ask the cashier to take the payment on folio {number}, then check the guest out.', { number: bill.folio_number })}
          </p>
        )}
        {blocked && !bill.can_allow_unpaid && (
          <p className="text-sm text-slate-500">{t('Only a manager can let the guest leave without paying.')}</p>
        )}
        {allowing && (
          <FormSection title={t('Leave without paying')}>
            <p className="text-sm text-slate-600">{t('The debt stays open on the folio. Your name and the reason are recorded.')}</p>
            <div>
              <label className={labelClass} htmlFor="unpaid-reason">{t('Reason *')}</label>
              <textarea id="unpaid-reason" rows={3} maxLength={255} value={reason} autoFocus
                onChange={(e) => setReason(e.target.value)} className={inputClass} />
            </div>
          </FormSection>
        )}
      </>}
    </SlideOver>
  );
}
