'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { parseISO } from 'date-fns';
import {
  ArrowLeftIcon, CheckCircleIcon, CreditCardIcon, HomeModernIcon, PlusIcon, XCircleIcon,
} from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import PaymentFields, { EMPTY_PAYMENT, paymentBody } from '@/components/billing/PaymentFields';
import AddRoomsPanel from '@/components/reservations/AddRoomsPanel';
import StatusBadge from '@/components/reservations/StatusBadge';
import {
  ConfirmDialog, FormSection, LoadingState, PageBody, PageHeader, SlideOver, SlideOverActions, StatCard, StatGrid,
  Toast, btnPrimary, btnSecondary, inputClass, labelClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { WHY_NOT_CANCELLED, bookingPaymentsUrl, bookingService, type BookedRoom, type Booking } from '@/lib/bookings';
import { showDate, toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { t, tCode } from '@/lib/i18n';
import { canCheckInReservation, canCheckOutReservation, canCreateReservation } from '@/lib/objectRules';
import { isDefiniteAnswer, sendError, sendOnce } from '@/lib/requestKey';
import { reservationService, roomTypeService } from '@/lib/services';

const day = (value: string) => showDate(parseISO(value));
const small = 'inline-flex items-center rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50';

/** All rooms of one booking: each is a reservation with its own guest and bill. */
export default function BookingPage() {
  const params = useParams();
  const id = String(Array.isArray(params?.id) ? params.id[0] : params?.id);
  const { can, permissions } = usePermissions();
  const canCancel = can('reservations.cancel');
  const canAdd = canCreateReservation(permissions);
  const [booking, setBooking] = useState<Booking | null>(null);
  const [problem, setProblem] = useState('');
  const [roomTypes, setRoomTypes] = useState<{ id: number; name: string }[]>([]);
  const [panel, setPanel] = useState<'none' | 'confirm' | 'cancel' | 'add' | 'pay'>('none');
  const [taking, setTaking] = useState<BookedRoom | null>(null);
  const [reason, setReason] = useState('');
  const [pay, setPay] = useState(EMPTY_PAYMENT);
  const [payReload, setPayReload] = useState(0);
  const [busy, setBusy] = useState(false);
  const working = useRef(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      setBooking(await bookingService.get(id));
      setProblem('');
    } catch (err) {
      setProblem(apiErrorMessage(err, t('The booking cannot be loaded.')));
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (canAdd) roomTypeService.getAll().then((data: any) => setRoomTypes(data.results ?? data)).catch(() => {});
  }, [canAdd]);

  const back = <Link href="/reservations" className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" /> {t('Back')}</Link>;
  if (!booking) {
    return (
      <Layout>
        <PageBody>
          {problem ? <><p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{problem}</p>{back}</> : <LoadingState />}
        </PageBody>
      </Layout>
    );
  }

  const { rooms, totals } = booking;
  const money = (amount: string) => formatMoney(amount, booking.currency);
  const toConfirm = rooms.filter((r) => r.can_confirm);
  const toCancel = rooms.filter((r) => r.can_cancel);
  const stay = rooms.filter((r) => !r.can_cancel && r.status !== 'CANCELLED');
  // the room whose dates an added room gets: not one whose last night is over, while another stays on
  const on = rooms.filter((r) => ['PENDING', 'CONFIRMED', 'CHECKED_IN'].includes(r.status));
  const active = on.find((r) => r.check_out_date > toLocalDateString()) ?? on[0];
  const owed = Number(totals.bills?.balance ?? 0);
  const guest = `${booking.guest.first_name} ${booking.guest.last_name}`.trim();
  const close = () => { setPanel('none'); setTaking(null); setError(''); };
  const openPanel = (next: typeof panel) => { setError(''); setPanel(next); };

  /** Run one action, then show the booking as it is now; an error stays in the open panel. */
  const run = async (work: () => Promise<string>, failed: (err: unknown) => string = (err) => apiErrorMessage(err)) => {
    if (working.current) return;
    working.current = true;
    setBusy(true);
    setError('');
    try {
      const msg = await work();
      setToast({ msg, ok: true });
      close();
    } catch (err: any) {
      setError(failed(err));
      if (err?.response?.status === 409) setPayReload((n) => n + 1);
    } finally {
      working.current = false;
      setBusy(false);
      load();
    }
  };

  const confirmAll = () => run(async () => { await bookingService.confirm(booking.id); return t('All rooms confirmed'); });
  const cancelAll = () => run(async () => {
    const done = await bookingService.cancel(booking.id, reason);
    return t('Rooms cancelled: {count}', { count: done.cancelled.length });
  });
  const takeOff = () => run(async () => {
    await reservationService.cancel(taking!.id, reason);
    return t('{number} cancelled', { number: taking!.confirmation_number });
  });
  const payAll = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      const done = await sendOnce(`pay-booking:${booking.id}`, (key) =>
        bookingService.pay(booking.id, { ...paymentBody(pay), idempotency_key: key }));
      if (done.replayed) return t('This payment was already recorded');
      return Number(done.balance) > 0
        ? t('Payment recorded. Still open: {amount}', { amount: money(done.balance) })
        : t('Payment recorded. All bills of the booking are paid.');
    }, (err) => (isDefiniteAnswer(err) ? apiErrorMessage(err, t('Failed to record payment')) : sendError(err)));
  };

  const problemBox = error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>;
  const reasonField = (
    <div>
      <label className={labelClass} htmlFor="cancel-reason">{t('Reason')} <span className="font-normal text-gray-400">{t('(optional)')}</span></label>
      <textarea id="cancel-reason" rows={3} maxLength={1000} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} />
    </div>
  );
  const cancelButtons = (label: string, onClick: () => void) => <>
    <button type="button" onClick={close} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">{t('Go Back')}</button>
    <button type="button" onClick={onClick} disabled={busy} className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60">
      {busy ? t('Cancelling…') : label}
    </button>
  </>;

  return (
    <Layout>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={HomeModernIcon} title={t('Booking {code}', { code: booking.code })}
          crumbs={[{ label: t('Reservations'), href: '/reservations' }]}
          subtitle={<>
            {guest}{booking.guest.phone ? ` · ${booking.guest.phone}` : ''}
            {booking.check_in_date && booking.check_out_date && ` · ${day(booking.check_in_date)} – ${day(booking.check_out_date)}`}
            {booking.group && <>{' · '}<Link href={`/reservations/groups/${booking.group.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{t('Group {name}', { name: booking.group.name })}</Link></>}
          </>}
          actions={<>
            {back}
            {canCancel && toCancel.length > 0 && <button onClick={() => { setReason(''); openPanel('cancel'); }} className={btnSecondary}><XCircleIcon className="h-4 w-4" /> {t('Cancel all')}</button>}
            {can('reservations.edit') && toConfirm.length > 0 && <button onClick={() => openPanel('confirm')} className={btnSecondary}><CheckCircleIcon className="h-4 w-4" /> {t('Confirm all')}</button>}
            {canAdd && active && <button onClick={() => openPanel('add')} className={btnSecondary}><PlusIcon className="h-4 w-4" /> {t('Add a room')}</button>}
            {can('billing.payment') && owed > 0 && <button onClick={() => { setPay(EMPTY_PAYMENT); openPanel('pay'); }} className={btnPrimary}><CreditCardIcon className="h-4 w-4" /> {t('Pay for all rooms')}</button>}
          </>} />

        <StatGrid cols={4}>
          <StatCard label={t('Rooms')} value={totals.rooms} hint={Object.entries(totals.statuses).map(([s, n]) => `${n} ${tCode(s)}`).join(', ')} />
          <StatCard label={t('Price before tax')} value={money(totals.price)} />
          {totals.bills && <StatCard label={t('Paid so far')} tone="green" value={money(totals.bills.paid)} />}
          {totals.bills && <StatCard label={t('Still to pay')} tone={owed > 0 ? 'red' : 'default'} value={money(totals.bills.balance)} hint={t('on the bills made so far')} />}
        </StatGrid>

        <ul className="space-y-3">
          {rooms.map((r) => (
            <li key={r.id} data-testid="booked-room" className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
                <div className="min-w-0 space-y-0.5 text-sm">
                  <p className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{[r.room_number && t('Room {number}', { number: r.room_number }), r.room_type_name].filter(Boolean).join(' · ') || t('Room')}</span>
                    <StatusBadge status={r.status} />
                  </p>
                  <p className="break-words text-slate-600">{r.guest.name}</p>
                  <p className="text-xs text-slate-500">
                    {day(r.check_in_date)} – {day(r.check_out_date)} · {r.nights === 1 ? t('1 night') : t('{count} nights', { count: r.nights })} · {t('Adults: {count}', { count: r.adults })}{r.children > 0 && `, ${t('children: {count}', { count: r.children })}`}
                  </p>
                  <Link href={`/reservations/${r.id}`} className="inline-block text-xs font-semibold text-brand-600 hover:text-brand-700">{r.confirmation_number}</Link>
                </div>
                <div className="text-sm sm:text-right">
                  <p className="font-semibold text-slate-900">{money(r.total_amount)}</p>
                  {r.bill && (
                    <p className="text-xs text-slate-500">
                      <Link href={`/billing/${r.bill.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{t('Bill {number}', { number: r.bill.folio_number })}</Link>
                      <span className={Number(r.bill.balance) > 0 ? 'block font-semibold text-red-600' : 'block text-emerald-600'}>
                        {Number(r.bill.balance) > 0 ? t('{amount} to pay', { amount: money(r.bill.balance) })
                          : Number(r.bill.balance) < 0 ? t('{amount} paid in advance', { amount: money(String(-Number(r.bill.balance))) })
                            : t('Nothing to pay')}
                      </span>
                    </p>
                  )}
                </div>
              </div>
              {(canCheckInReservation(permissions, r.status) || canCheckOutReservation(permissions, r.status) || (canCancel && r.can_cancel)) && (
                <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
                  {canCheckInReservation(permissions, r.status) && <Link href={`/reservations?view=${r.id}&do=checkin`} className={small}>{t('Check in')}</Link>}
                  {canCheckOutReservation(permissions, r.status) && <Link href={`/reservations?view=${r.id}&do=checkout`} className={small}>{t('Check out')}</Link>}
                  {canCancel && r.can_cancel && <button onClick={() => { setReason(''); setError(''); setTaking(r); }} className={`${small} !text-red-600`}>{t('Take this room off')}</button>}
                </div>
              )}
            </li>
          ))}
        </ul>
      </PageBody>

      <ConfirmDialog open={panel === 'confirm'} danger={false} busy={busy} title={t('Confirm all rooms')} confirmLabel={t('Confirm')}
        message={<>{t('Rooms that wait for a confirmation: {count}.', { count: toConfirm.length })}{problemBox}</>} onConfirm={confirmAll} onCancel={close} />

      <SlideOver open={panel === 'cancel'} onClose={close} icon={XCircleIcon} title={t('Cancel all rooms')} subtitle={booking.code}
        footer={cancelButtons(t('Cancel these rooms'), cancelAll)}>
        {problemBox}
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-semibold">{t('These rooms will be cancelled:')}</p>
          <ul className="mt-1 list-disc pl-5">{toCancel.map((r) => <li key={r.id}>{r.confirmation_number} · {r.room_type_name} · {r.guest.name}</li>)}</ul>
          <p className="mt-2">{t('This action cannot be undone.')}</p>
        </div>
        {stay.length > 0 && (
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
            <p className="font-semibold">{t('These rooms stay as they are:')}</p>
            <ul className="mt-1 list-disc pl-5">{stay.map((r) => <li key={r.id}>{r.confirmation_number} · {r.guest.name}. {t(WHY_NOT_CANCELLED[r.status] ?? r.status)}</li>)}</ul>
          </div>
        )}
        <FormSection title={t('Reason')}>{reasonField}</FormSection>
      </SlideOver>

      <SlideOver open={!!taking} onClose={close} icon={XCircleIcon} title={t('Take this room off')} subtitle={taking?.confirmation_number}
        footer={cancelButtons(t('Cancel this room'), takeOff)}>
        {problemBox}
        <p className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {t('Only {room} of {guest} is cancelled. The other rooms stay booked.', { room: taking?.room_type_name ?? t('Room'), guest: taking?.guest.name })}
        </p>
        <FormSection title={t('Reason')}>{reasonField}</FormSection>
      </SlideOver>

      {panel === 'add' && active && (
        <AddRoomsPanel reservation={active} groupId={booking.group?.id} roomTypes={roomTypes} onClose={close}
          onDone={(made) => { if (made.booking) setBooking(made.booking); setToast({ msg: t('Room added'), ok: true }); close(); }} />
      )}

      <SlideOver open={panel === 'pay'} onClose={close} icon={CreditCardIcon} title={t('Pay for all rooms')}
        subtitle={t('Balance due: {amount}', { amount: totals.bills ? money(totals.bills.balance) : '' })}
        onSubmit={payAll} footer={<SlideOverActions onCancel={close} saving={busy} saveLabel={t('Record Payment')} />}>
        {problemBox}
        <p className="text-sm text-slate-600">{t('The money is shared out over the open bills, room by room. Each bill shows its own part.')}</p>
        <PaymentFields folioId={`booking-${booking.id}`} url={bookingPaymentsUrl(booking.id)} form={pay} reload={payReload}
          onChange={(patch) => setPay((f) => ({ ...f, ...patch }))} />
      </SlideOver>
    </Layout>
  );
}
