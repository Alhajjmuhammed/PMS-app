'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import clsx from 'clsx';
import { parseISO } from 'date-fns';
import { ArrowLeftIcon, CheckCircleIcon, PencilIcon, PlusIcon, UserGroupIcon, XCircleIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import GroupForm from '@/components/reservations/GroupForm';
import StatusBadge from '@/components/reservations/StatusBadge';
import {
  ConfirmDialog, DetailSection, EmptyState, LoadingState, PageBody, PageHeader, SlideOver, StatCard, StatGrid, TableCard,
  Toast, btnPrimary, btnSecondary, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { HOLD_TEXT, groupService, type Group } from '@/lib/bookings';
import { showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { msg, t } from '@/lib/i18n';
import { canCancelReservation, canCreateReservation } from '@/lib/objectRules';

const day = (value: string) => showDate(parseISO(value));

export default function GroupPage() {
  const params = useParams();
  const id = String(Array.isArray(params?.id) ? params.id[0] : params?.id);
  const { can, permissions } = usePermissions();
  const canEdit = can('reservations.edit');
  const canCancel = can('reservations.cancel');
  const [group, setGroup] = useState<Group | null>(null);
  const [bookings, setBookings] = useState<any[]>([]);
  const [problem, setProblem] = useState('');
  const [panel, setPanel] = useState<'none' | 'edit' | 'confirm' | 'cancel'>('none');
  const [cancelBookings, setCancelBookings] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      const [g, list] = await Promise.all([groupService.get(id), groupService.reservations(id)]);
      setGroup(g);
      setBookings(list);
      setProblem('');
    } catch (err) {
      setProblem(apiErrorMessage(err, t('The group cannot be loaded.')));
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const back = <Link href="/reservations/groups" className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" /> {t('Back')}</Link>;
  if (!group) {
    return (
      <Layout>
        <PageBody>
          {problem ? <><p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{problem}</p>{back}</> : <LoadingState />}
        </PageBody>
      </Layout>
    );
  }

  const stillOn = bookings.filter((r) => canCancelReservation(permissions, r.status));
  const kept = group.rooms.reduce((sum, r) => sum + r.left, 0);
  const open = group.status !== 'CANCELLED' && group.hold_state !== 'OVER';
  const close = () => { setPanel('none'); setError(''); };

  const confirm = async () => {
    setBusy(true);
    try {
      await groupService.confirm(group.id);
      setToast({ msg: t('Group confirmed'), ok: true });
      load();
    } catch (err) {
      setToast({ msg: apiErrorMessage(err), ok: false });
    } finally {
      setBusy(false);
      close();
    }
  };
  const cancel = async () => {
    setBusy(true);
    setError('');
    try {
      const done = await groupService.cancel(group.id, cancelBookings);
      const text = [t('Group cancelled'), cancelBookings && t('Rooms cancelled: {count}', { count: done.cancelled }),
        done.kept.length > 0 && t('not cancelled: {numbers}', { numbers: done.kept.join(', ') })];
      setToast({ msg: text.filter(Boolean).join(' · '), ok: true });
      close();
      load();
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Layout>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={UserGroupIcon} title={group.name}
          crumbs={[{ label: t('Reservations'), href: '/reservations' }, { label: t('Groups'), href: '/reservations/groups' }]}
          subtitle={<span className="flex flex-wrap items-center gap-2">{group.code} · {day(group.check_in_date)} – {day(group.check_out_date)} <StatusBadge status={group.status} /></span>}
          actions={<>
            {back}
            {canCancel && group.status !== 'CANCELLED' && (
              <button onClick={() => { setCancelBookings(false); setPanel('cancel'); }} className={btnSecondary}><XCircleIcon className="h-4 w-4" /> {t('Cancel group')}</button>
            )}
            {canEdit && can('rooms.view') && open && <button onClick={() => setPanel('edit')} className={btnSecondary}><PencilIcon className="h-4 w-4" /> {t('Edit')}</button>}
            {canEdit && group.status === 'TENTATIVE' && open && <button onClick={() => setPanel('confirm')} className={btnSecondary}><CheckCircleIcon className="h-4 w-4" /> {t('Confirm group')}</button>}
            {canCreateReservation(permissions) && open && (
              <Link href={`/reservations/new?group=${group.id}`} className={btnPrimary}><PlusIcon className="h-4 w-4" /> {t('Book rooms')}</Link>
            )}
          </>} />

        <p role="status" className={clsx('rounded-xl px-4 py-3 text-sm', group.hold_state === 'HOLDING' ? 'bg-emerald-50 text-emerald-800'
          : group.hold_state === 'NO_ROOMS' ? 'bg-amber-50 text-amber-800' : 'bg-slate-100 text-slate-600')}>
          {group.hold_state === 'HOLDING'
            ? group.cutoff_date
              ? t('Rooms kept until {date}: {count}. After that day they are free for others.', { count: kept, date: day(group.cutoff_date) })
              : t('Rooms kept until the group leaves: {count}.', { count: kept })
            : t(group.hold_state === 'NO_ROOMS' ? msg('This group keeps no rooms yet.') : HOLD_TEXT[group.hold_state])}
          {group.hold_state === 'HOLDING' && group.status === 'TENTATIVE' && ` ${t('The group is not confirmed yet.')}`}
          {group.hold_state === 'NO_ROOMS' && canEdit && can('rooms.view') && open && (
            <>{' '}<button onClick={() => setPanel('edit')} className="font-semibold underline">{t('Choose room types')}</button></>
          )}
        </p>

        <StatGrid cols={4}>
          <StatCard label={t('Rooms wanted')} value={group.rooms_blocked} />
          <StatCard label={t('Rooms booked')} tone="green" value={group.rooms_picked_up} />
          <StatCard label={t('Still kept')} tone="brand" value={kept} />
          <StatCard label={t('Price per room and night')} value={Number(group.group_rate) > 0 ? formatMoney(group.group_rate) : t("The hotel's price")} />
        </StatGrid>

        {group.rooms.length > 0 && (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Room Type')}</th>
                  {[t('Wanted'), t('Booked'), t('Still kept')].map((x) => <th key={x} className={clsx(thClass, '!text-right')}>{x}</th>)}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {group.rooms.map((r) => (
                  <tr key={r.room_type} className={trClass}>
                    <td className={clsx(tdClass, 'font-medium text-slate-700')}>{r.room_type_name}</td>
                    <td className={clsx(tdClass, 'text-right')}>{r.rooms}</td>
                    <td className={clsx(tdClass, 'text-right')}>{r.picked_up}</td>
                    <td className={clsx(tdClass, 'text-right font-semibold')}>{r.left}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}

        {group.hold_state === 'HOLDING' && group.rooms.some((r) => r.picked_up > 0 && r.left > r.rooms - r.picked_up) && (
          <p className="text-sm text-slate-500">
            {t('Some rooms are booked for fewer nights than the group stays. On the other nights their rooms are still kept.')}
          </p>
        )}

        <section className="space-y-2">
          <h2 className="font-semibold text-slate-800">{t('Bookings of this group')}</h2>
          <TableCard>
            {bookings.length === 0 ? <EmptyState icon={UserGroupIcon} title={t('No rooms booked for this group yet.')} /> : (
              <ul className="divide-y divide-slate-100">
                {bookings.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3 text-sm">
                    <span className="min-w-0">
                      <Link href={`/reservations/${r.id}`} className="font-semibold text-brand-600 hover:text-brand-700">{r.confirmation_number}</Link>
                      {' · '}{r.guest?.first_name} {r.guest?.last_name}
                      <span className="block text-xs text-slate-500">
                        {[r.rooms?.[0]?.room_type_name, r.assigned_room_number && t('Room {number}', { number: r.assigned_room_number }), `${day(r.check_in_date)} – ${day(r.check_out_date)}`].filter(Boolean).join(' · ')}
                        {r.booking && <>{' · '}<Link href={`/reservations/bookings/${r.booking.id}`} className="font-semibold hover:text-brand-700">{r.booking.code}</Link></>}
                      </span>
                    </span>
                    <StatusBadge status={r.status} />
                  </li>
                ))}
              </ul>
            )}
          </TableCard>
        </section>

        <DetailSection title={t('Contact')} rows={[
          [t('Contact person'), group.contact_name], [t('Phone'), group.contact_phone], [t('Email'), group.contact_email],
          ...(Number(group.deposit_required) > 0 ? [[t('Deposit asked'), formatMoney(group.deposit_required)] as [string, string]] : []),
          [t('Notes'), group.notes],
        ]} />
      </PageBody>

      {panel === 'edit' && <GroupForm group={group} onClose={close} onSaved={(g) => { setGroup(g); close(); setToast({ msg: t('Group saved'), ok: true }); }} />}
      <ConfirmDialog open={panel === 'confirm'} danger={false} busy={busy} title={t('Confirm group')} confirmLabel={t('Confirm')}
        message={t('Confirm {name}? Its rooms stay kept as they are.', { name: group.name })} onConfirm={confirm} onCancel={close} />
      <SlideOver open={panel === 'cancel'} onClose={close} icon={XCircleIcon} title={t('Cancel group')} subtitle={group.name} footer={<>
        <button type="button" onClick={close} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">{t('Go Back')}</button>
        <button type="button" onClick={cancel} disabled={busy} className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60">
          {busy ? t('Cancelling…') : t('Cancel group')}
        </button>
      </>}>
        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
        <p className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {t('The rooms kept for the group are free for others at once. This action cannot be undone.')}
        </p>
        {stillOn.length > 0 && (
          <fieldset className="space-y-2 text-sm">
            <legend className="mb-2 font-semibold text-slate-700">{t('Rooms booked for this group: {count}. What happens with them?', { count: stillOn.length })}</legend>
            <label className="flex items-start gap-2"><input type="radio" name="bookings" className="mt-1" checked={!cancelBookings} onChange={() => setCancelBookings(false)} /> {t('Keep these bookings')}</label>
            <label className="flex items-start gap-2"><input type="radio" name="bookings" className="mt-1" checked={cancelBookings} onChange={() => setCancelBookings(true)} /> {t('Cancel these bookings too')}</label>
          </fieldset>
        )}
      </SlideOver>
    </Layout>
  );
}
