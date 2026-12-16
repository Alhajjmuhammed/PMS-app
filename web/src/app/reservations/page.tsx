'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useAuth, usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage, isForbiddenError } from '@/lib/apiErrors';
import {
  canCancelReservation, canCheckInReservation, canCheckOutReservation, canConfirmReservation, canCreateReservation,
  canEditReservation, canMarkNoShow, canReinstateReservation, deniedLookupMessage,
} from '@/lib/objectRules';
import Layout from '@/components/Layout';
import GuestEmails from '@/components/GuestEmails';
import RoomMovePanel from '@/components/RoomMovePanel';
import RoomMoves from '@/components/RoomMoves';
import StayRoomCharges from '@/components/StayRoomCharges';
import CheckOutPanel from '@/components/billing/CheckOutPanel';
import { formatMoney } from '@/lib/format';
import RoomLines, { EMPTY_ROOM, roomsBody, type RoomLine } from '@/components/reservations/RoomLines';
import StatusBadge from '@/components/reservations/StatusBadge';
import AddRoomsPanel from '@/components/reservations/AddRoomsPanel';
import { bookingService, groupService, type Group } from '@/lib/bookings';
import { sendError, sendOnce } from '@/lib/requestKey';
import { reservationService, guestService, roomTypeService, roomService } from '@/lib/services';
import clsx from 'clsx';
import { parseISO } from 'date-fns';
import { toLocalDateString, hotelTime, showDate } from '@/lib/dates';
import {
  PlusIcon, EyeIcon, PencilSquareIcon,
  XCircleIcon, CalendarDaysIcon, ChevronLeftIcon, ChevronRightIcon,
  CheckCircleIcon, ArrowRightCircleIcon, ArrowLeftCircleIcon,
  ClockIcon, ArrowsRightLeftIcon, Squares2X2Icon, NoSymbolIcon, MagnifyingGlassIcon, CalendarIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, DetailSection, Toast, ConfirmDialog, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { msg, t, tCode } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

/* ── Types ─────────────────────────────────────────────────── */
interface GuestSummary {
  id: number;
  first_name: string;
  last_name: string;
  email?: string;
  phone?: string;
  nationality?: string;
}

interface ReservationRoom {
  id: number;
  room: number | null;
  room_number: string | null;
  room_type: number | null;
  room_type_name: string | null;
  rate_per_night: string | number;
  total_rate: string | number;
  nightly_rates?: { date: string; rate: string }[];
  adults: number;
  children: number;
}

interface Reservation {
  id: number;
  confirmation_number: string;
  hotel: number;
  guest: GuestSummary;
  check_in_date: string;
  check_out_date: string;
  nights: number;
  adults: number;
  children: number;
  status: string;
  source: string;
  channel?: number | null;
  channel_name?: string | null;
  external_id?: string;
  rate_plan?: string;
  total_amount: string | number;
  special_requests?: string;
  rooms: ReservationRoom[];
  created_at: string;
  created_by_name?: string | null;
  modified_by_name?: string | null;
  cancelled_by_name?: string | null;
  checked_in_by_name?: string | null;
  checked_out_by_name?: string | null;
  assigned_room_number?: string | null;
  /** The booking this room was booked with, when it has several rooms. */
  booking?: { id: number; code: string; rooms: number } | null;
  group?: { id: number; code: string; name: string } | null;
}

interface RoomType {
  id: number;
  name: string;
  base_rate?: string | number;
}

interface Guest {
  id: number;
  first_name: string;
  last_name: string;
  email?: string;
  phone?: string;
}

interface Room {
  id: number;
  room_number: string;
  room_type?: number;
  room_type_name?: string;
  status: string;
}

type Panel = 'none' | 'view' | 'create' | 'cancel' | 'checkin' | 'checkout' | 'move' | 'more';

const STATUS_TABS = ['ALL', 'PENDING', 'CONFIRMED', 'CHECKED_IN', 'CHECKED_OUT', 'CANCELLED', 'NO_SHOW'];

const SOURCE_OPTIONS = [
  { value: 'DIRECT',       label: msg('Direct Booking') },
  { value: 'PHONE',        label: msg('Phone') },
  { value: 'EMAIL',        label: msg('Email') },
  { value: 'WALK_IN',      label: msg('Walk-in') },
  { value: 'WEBSITE',      label: msg('Website') },
  { value: 'OTA',          label: 'OTA' },
  { value: 'CORPORATE',    label: msg('Corporate') },
  { value: 'TRAVEL_AGENT', label: msg('Travel Agent') },
];

const EMPTY_FORM = {
  guest_id: '',
  check_in_date: '',
  check_out_date: '',
  source: 'DIRECT',
  special_requests: '',
};

/* ── Pagination helper ─────────────────────────────────────── */
const PAGE_SIZE = 15;

function paginate<T>(items: T[], page: number): T[] {
  return items.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
}

/** "Room 12 · Standard · Vacant Clean" in the list of free rooms. */
const roomLabel = (r: { room_number: string; room_type_name?: string; status: string }) => [
  t('Room {number}', { number: r.room_number }), r.room_type_name, r.status === 'VC' ? t('Vacant Clean') : t('Vacant Dirty'),
].filter(Boolean).join(' · ');

/* ═══════════════════════════════════════════════════════════ */
export default function ReservationsPage() {
  const router = useRouter();
  const { can, permissions } = usePermissions();
  const { user } = useAuth();
  // What the user may do (each matches the permission of its API call).
  const canCreate   = canCreateReservation(permissions);
  // Lookups the server refused (403): the form says so instead of showing an empty list.
  const [deniedLookups, setDeniedLookups] = useState<string[]>([]);
  const pendingView = useRef<number | null>(null);
  const pendingAct = useRef<'checkin' | 'checkout' | null>(null);
  /** The booking page that sent the person here for one room. */
  const backTo = useRef<string | null>(null);
  const canCheckIn  = can('frontdesk.checkin') && can('rooms.view');
  const [reservations, setReservations]     = useState<Reservation[]>([]);
  const [loading, setLoading]               = useState(true);
  const [statusFilter, setStatusFilter]     = useState('ALL');
  const [search, setSearch]                 = useState('');
  const [page, setPage]                     = useState(1);
  const [panel, setPanel]                   = useState<Panel>('none');
  const [selected, setSelected]             = useState<Reservation | null>(null);
  const [toast, setToast]                   = useState<{ msg: string; ok: boolean } | null>(null);
  const [saving, setSaving]                 = useState(false);
  const [cancelReason, setCancelReason]     = useState('');
  const [form, setForm]                     = useState({ ...EMPTY_FORM });
  const [formRooms, setFormRooms]           = useState<RoomLine[]>([{ ...EMPTY_ROOM }]);
  const [formGroup, setFormGroup]           = useState<Group | null>(null);
  const [formError, setFormError]           = useState('');
  const [guests, setGuests]                 = useState<Guest[]>([]);
  const [roomTypes, setRoomTypes]           = useState<RoomType[]>([]);
  const [rooms, setRooms]                   = useState<Room[]>([]);
  const [checkInRoomId, setCheckInRoomId]   = useState('');
  const [pendingAction, setPendingAction]   = useState<{ kind: 'noshow'; r: Reservation } | null>(null);

  /* load data */
  useEffect(() => {
    loadAll();
    // ?status=CONFIRMED preselects a tab, ?new=1 opens the create form
    // (read from the URL directly: useSearchParams would need a Suspense boundary)
    const searchParams = new URLSearchParams(window.location.search);
    const st = searchParams.get('status');
    if (st && STATUS_TABS.includes(st)) setStatusFilter(st);
    if (searchParams.get('new') === '1' && canCreate) {
      openCreate();
      // ?group=<id>: the rooms are taken from what is kept for the group
      const g = Number(searchParams.get('group'));
      if (g) bookForGroup(g);
    }
    // ?view=<id> (from /reservations/<id>) opens that reservation once loaded; from the page
    // of its booking with &do=checkin or checkout, and back there afterwards.
    const v = Number(searchParams.get('view'));
    if (v) pendingView.current = v;
    const what = searchParams.get('do');
    if (what === 'checkin' || what === 'checkout') pendingAct.current = what;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function loadAll() {
    setLoading(true);
    try {
      // Form data only for what the user can do (a read-only user triggers no 403s).
      const empty = Promise.resolve([] as any);
      const denied: string[] = [];
      // A refused lookup (403) leaves its list empty and is named in the form.
      const lookup = (name: string, p: Promise<any>) => p.catch((err) => {
        if (!isForbiddenError(err)) throw err;
        denied.push(name);
        return [];
      });
      const [resData, guestData, rtData, roomData] = await Promise.all([
        reservationService.getAll({ page_size: 500 }),
        canCreate ? lookup('guests', guestService.getAll({ page_size: 500 })) : empty,
        canCreate ? lookup('room types', roomTypeService.getAll()) : empty,
        canCheckIn ? lookup('rooms', roomService.getAll({ page_size: 500 })) : empty,
      ]);
      setDeniedLookups(denied);
      const list: Reservation[] = resData.results ?? resData;
      setReservations(list);
      if (pendingView.current) {
        const wanted = pendingView.current;
        pendingView.current = null;
        // an older one is not among the first 500
        const r = list.find((x) => x.id === wanted) ?? await reservationService.getById(wanted).catch(() => null);
        const act = pendingAct.current;
        pendingAct.current = null;
        if (r && act && r.booking) backTo.current = `/reservations/bookings/${r.booking.id}`;
        if (r && act === 'checkin' && canCheckInReservation(permissions, r.status)) openCheckin(r);
        else if (r && act === 'checkout' && canCheckOutReservation(permissions, r.status)) { setSelected(r); setPanel('checkout'); }
        else if (r) openView(r);
        else showToast(t('Reservation not found'), false);
      }
      setGuests(guestData.results ?? guestData);
      setRoomTypes(rtData.results ?? rtData);
      setRooms(roomData.results ?? roomData);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load data')), false);
    } finally {
      setLoading(false);
    }
  }

  function showToast(msg: string, ok = true) {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  }

  /* filtering */
  const filtered = reservations.filter(r => {
    const matchStatus = statusFilter === 'ALL' || r.status === statusFilter;
    // every word typed, in any order: "Asha Mushi", "mushi 401"
    const about = [
      r.confirmation_number, r.guest?.first_name, r.guest?.last_name, r.guest?.email, r.guest?.phone,
      r.assigned_room_number, r.external_id, r.booking?.code, r.group?.name, r.group?.code,
    ].join(' ').toLowerCase();
    return matchStatus && search.toLowerCase().split(/\s+/).every((word) => about.includes(word));
  });

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);   // the list got shorter (check-in from the last page of a tab)
  const paged = paginate(filtered, safePage);

  const createDenied = deniedLookups.filter((n) => n !== 'rooms');

  /* open panels */
  function openView(r: Reservation) { setSelected(r); setPanel('view'); }
  function openCreate() {
    setForm({ ...EMPTY_FORM });
    setFormRooms([{ ...EMPTY_ROOM }]);
    setFormGroup(null);
    setFormError('');
    setPanel('create');
  }
  async function bookForGroup(id: number) {
    try {
      const g = await groupService.get(id);
      setFormGroup(g);
      setForm((f) => ({ ...f, check_in_date: g.check_in_date, check_out_date: g.check_out_date }));
      const kept = g.rooms.find((r) => r.left > 0) ?? g.rooms[0];
      if (kept) setFormRooms([{ ...EMPTY_ROOM, room_type_id: String(kept.room_type) }]);
    } catch (err) {
      setFormError(apiErrorMessage(err, t('The group cannot be loaded.')));
    }
  }
  function openCancel(r: Reservation) { setSelected(r); setCancelReason(''); setPanel('cancel'); }
  function openCheckin(r: Reservation) { setSelected(r); setCheckInRoomId(''); setPanel('checkin'); }
  /** Also goes back to the booking page that sent the person here for a check-in or check-out. */
  function closePanel() {
    setPanel('none');
    setSelected(null);
    if (backTo.current) router.push(backTo.current);
    backTo.current = null;
  }
  function done() {
    const leaving = !!backTo.current;
    closePanel();
    if (!leaving) loadAll();
  }

  /* form field change */
  function fc(e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) {
    setForm(p => ({ ...p, [e.target.name]: e.target.value }));
  }

  /* CREATE */
  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError('');
    if (!form.guest_id) { setFormError(t('Please select a guest.')); return; }
    if (formRooms.some((r) => !r.room_type_id)) { setFormError(t('Please select a room type.')); return; }
    if (!form.check_in_date || !form.check_out_date) { setFormError(t('Check-in and check-out dates are required.')); return; }
    if (form.check_out_date <= form.check_in_date) { setFormError(t('Check-out must be after check-in.')); return; }

    setSaving(true);
    try {
      const common = {
        guest_id: parseInt(form.guest_id),
        check_in_date: form.check_in_date,
        check_out_date: form.check_out_date,
        source: form.source,
        special_requests: form.special_requests,
      };
      if (formRooms.length > 1 || formGroup) {
        const made = await sendOnce('booking', (key) => bookingService.create({
          ...common, idempotency_key: key, rooms: roomsBody(formRooms), ...(formGroup ? { group_id: formGroup.id } : {}),
        }));
        const number = made.booking?.code ?? made.reservations[0]?.confirmation_number;
        showToast(made.replayed ? t('This booking was already saved: {number}', { number }) : t('Booking {number} created', { number }));
        closePanel();
        if (made.booking) router.push(`/reservations/bookings/${made.booking.id}`);
        else if (formGroup) router.push(`/reservations/groups/${formGroup.id}`);
        else loadAll();
        return;
      }
      const { guest_name: _name, room_rate: _rate, ...room } = roomsBody(formRooms)[0];
      const made = await sendOnce('booking', (key) => reservationService.create({ idempotency_key: key, ...common, ...room }));
      showToast(made?.replayed
        ? t('This booking was already saved: {number}', { number: made.confirmation_number })
        : t('Reservation created successfully'));
      closePanel();
      loadAll();
    } catch (err: any) {
      setFormError(sendError(err, t('Failed to create reservation')));
    } finally {
      setSaving(false);
    }
  }

  /* CANCEL */
  async function handleCancel() {
    if (!selected) return;
    setSaving(true);
    try {
      await reservationService.cancel(selected.id, cancelReason);
      showToast(t('Reservation cancelled'));
      closePanel();
      loadAll();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to cancel reservation')), false);
    } finally {
      setSaving(false);
    }
  }

  /* CONFIRM */
  async function handleConfirm(r: Reservation) {
    setSaving(true);
    try {
      await reservationService.confirm(r.id);
      showToast(t('Reservation confirmed'));
      loadAll();
      // refresh selected if panel is open
      setSelected(prev => prev?.id === r.id ? { ...prev, status: 'CONFIRMED' } : prev);
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to confirm')), false);
    } finally {
      setSaving(false);
    }
  }

  /* CHECK-IN */
  async function handleCheckin() {
    if (!selected || !checkInRoomId) return;
    setSaving(true);
    try {
      await reservationService.checkIn(selected.id, parseInt(checkInRoomId));
      showToast(t('Guest checked in successfully'));
      done();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to check in')), false);
    } finally {
      setSaving(false);
    }
  }

  /* REINSTATE A NO-SHOW */
  async function handleReinstate(r: Reservation) {
    setSaving(true);
    try {
      await reservationService.reinstate(r.id);
      showToast(t('Reservation reinstated'));
      closePanel();
      loadAll();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to reinstate')), false);
    } finally {
      setSaving(false);
    }
  }

  /* NO-SHOW */
  async function handleNoShow(r: Reservation) {
    setPendingAction(null);
    setSaving(true);
    try {
      await reservationService.noShow(r.id);
      showToast(t('Marked as no-show'));
      closePanel();
      loadAll();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to mark no-show')), false);
    } finally {
      setSaving(false);
    }
  }

  const today = toLocalDateString(); // local day, not UTC

  /* ── Render ──────────────────────────────────────────────── */
  const countBy = (s: string) => reservations.filter(r => r.status === s).length;
  const statusTabs: { key: string; label: string; icon: React.ComponentType<React.SVGProps<SVGSVGElement>>; count: number }[] = [
    { key: 'ALL',         label: t('All'),         icon: Squares2X2Icon,       count: reservations.length },
    { key: 'PENDING',     label: t('Pending'),     icon: ClockIcon,            count: countBy('PENDING') },
    { key: 'CONFIRMED',   label: t('Confirmed'),   icon: CheckCircleIcon,      count: countBy('CONFIRMED') },
    { key: 'CHECKED_IN',  label: t('Checked In'),  icon: ArrowRightCircleIcon, count: countBy('CHECKED_IN') },
    { key: 'CHECKED_OUT', label: t('Checked Out'), icon: ArrowLeftCircleIcon,  count: countBy('CHECKED_OUT') },
    { key: 'CANCELLED',   label: t('Cancelled'),   icon: XCircleIcon,          count: countBy('CANCELLED') },
    { key: 'NO_SHOW',     label: t('No Show'),     icon: NoSymbolIcon,         count: countBy('NO_SHOW') },
  ];
  // keep STATUS_TABS order as the source of truth for which tabs exist
  const orderedTabs = STATUS_TABS.map(k => statusTabs.find(tab => tab.key === k)!).filter(Boolean);

  return (
    <Layout>
      <Toast toast={toast} />

      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={CalendarDaysIcon}
          title={t('Reservations')}
          subtitle={filtered.length === 1 ? t('1 reservation') : t('{count} reservations', { count: filtered.length })}
          actions={<>
            <button onClick={() => router.push('/reservations/calendar')} className={btnSecondary}>
              <CalendarIcon className="w-4 h-4" /> {t('Calendar')}
            </button>
            {canCreate && (
              <button onClick={openCreate} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> {t('New Reservation')}
              </button>
            )}
          </>}
        />

        <StatGrid>
          <StatCard label={t('Total')} value={reservations.length} />
          <StatCard label={t('Confirmed')} value={countBy('CONFIRMED')} tone="brand" />
          <StatCard label={t('Checked In')} value={countBy('CHECKED_IN')} tone="green" />
          <StatCard label={t('Pending')} value={countBy('PENDING')} tone="amber" />
        </StatGrid>

        <Tabs
          active={statusFilter}
          onChange={s => { setStatusFilter(s); setPage(1); }}
          tabs={orderedTabs}
        />

        {/* Search */}
        <div className="relative max-w-md">
          <MagnifyingGlassIcon className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder={t('Search confirmation #, guest name…')}
            value={search}
            onChange={e => { setSearch(e.target.value); setPage(1); }}
            className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-300"
          />
        </div>

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : paged.length === 0 ? (
          <EmptyState icon={CalendarDaysIcon} title={t('No reservations found')} text={search ? t('Try clearing the search') : undefined} />
        ) : (
          <>
            <TableCard>
              <table className="table-actions w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Confirmation #')}</th>
                    <th className={thClass}>{t('Guest')}</th>
                    <th className={thClass}>{t('Room Type')}</th>
                    <th className={thClass}>{t('Room #')}</th>
                    <th className={thClass}>{t('Check-in')}</th>
                    <th className={thClass}>{t('Check-out')}</th>
                    <th className={thClass}>{t('Nights')}</th>
                    <th className={thClass}>{t('Status')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Total')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Actions')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paged.map(r => (
                    <tr key={r.id} className={clsx(trClass, 'cursor-pointer')} onClick={() => openView(r)}>
                      <td className={tdClass}>
                        <span className="font-mono text-xs font-semibold text-brand-700 bg-brand-50 px-2 py-0.5 rounded-md">{r.confirmation_number}</span>
                        {r.booking && (
                          <Link href={`/reservations/bookings/${r.booking.id}`} onClick={(e) => e.stopPropagation()}
                            className="mt-1 block text-xs font-semibold text-slate-500 hover:text-brand-700">
                            {t('{code} · {count} rooms', { code: r.booking.code, count: r.booking.rooms })}
                          </Link>
                        )}
                        {r.group && <span className="mt-0.5 block text-xs text-slate-400">{r.group.name}</span>}
                      </td>
                      <td className={tdClass}>
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center flex-shrink-0">
                            <span className="text-white text-xs font-bold">
                              {r.guest?.first_name?.[0]}{r.guest?.last_name?.[0]}
                            </span>
                          </div>
                          <span className="font-semibold text-slate-800">
                            {r.guest?.first_name} {r.guest?.last_name}
                          </span>
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'text-slate-600 text-xs')}>
                        {r.rooms?.[0]?.room_type_name ?? '—'}
                      </td>
                      <td className={clsx(tdClass, 'text-slate-600 text-xs font-medium')}>
                        {r.assigned_room_number
                          ? <span className="bg-emerald-50 text-emerald-700 px-2 py-0.5 rounded font-semibold">{r.assigned_room_number}</span>
                          : <span className="text-slate-300">—</span>}
                      </td>
                      <td className={clsx(tdClass, 'text-slate-700 text-xs')}>
                        {showDate(parseISO(r.check_in_date))}
                      </td>
                      <td className={clsx(tdClass, 'text-slate-700 text-xs')}>
                        {showDate(parseISO(r.check_out_date))}
                      </td>
                      <td className={clsx(tdClass, 'text-slate-600 text-xs')}>{r.nights ?? '—'}</td>
                      <td className={tdClass}><StatusBadge status={r.status} /></td>
                      <td className={clsx(tdClass, 'text-right font-semibold text-slate-900')}>
                        {formatMoney(r.total_amount)}
                      </td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <div className="flex items-center justify-end gap-0.5" onClick={e => e.stopPropagation()}>
                          <button
                            onClick={() => openView(r)}
                            title={t('View')}
                            className="p-1.5 rounded-lg text-blue-500 hover:text-blue-700 hover:bg-blue-50 transition-colors"
                          >
                            <EyeIcon className="w-4 h-4" />
                          </button>
                          {canEditReservation(permissions, r.status) && (
                            <button
                              onClick={() => router.push(`/reservations/${r.id}/edit`)}
                              title={t('Edit')}
                              className="p-1.5 rounded-lg text-slate-500 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                            >
                              <PencilSquareIcon className="w-4 h-4" />
                            </button>
                          )}
                          {can('frontdesk.room_move') && r.status === 'CHECKED_IN' && (
                            <button
                              onClick={() => { setSelected(r); setPanel('move'); }}
                              title={t('Move room')}
                              className="p-1.5 rounded-lg text-brand-500 hover:text-brand-700 hover:bg-brand-50 transition-colors"
                            >
                              <ArrowsRightLeftIcon className="w-4 h-4" />
                            </button>
                          )}
                          {canCancelReservation(permissions, r.status) && (
                            <button
                              onClick={() => openCancel(r)}
                              title={t('Cancel')}
                              className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors"
                            >
                              <XCircleIcon className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableCard>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
                <span className="text-sm text-slate-500">{t('{count} total', { count: filtered.length })}</span>
                <div className="flex items-center gap-1">
                  <button aria-label={t('Previous page')} onClick={() => setPage(Math.max(1, safePage - 1))} disabled={safePage === 1}
                    className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                    <ChevronLeftIcon className="w-4 h-4" />
                  </button>
                  <span className="px-2 text-sm text-slate-600">{t('Page {page} of {total}', { page: safePage, total: totalPages })}</span>
                  <button aria-label={t('Next page')} onClick={() => setPage(Math.min(totalPages, safePage + 1))} disabled={safePage === totalPages}
                    className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                    <ChevronRightIcon className="w-4 h-4" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* ── VIEW slide-over ── */}
      <SlideOver
        open={panel === 'view' && !!selected}
        onClose={closePanel}
        icon={CalendarDaysIcon}
        title={selected?.confirmation_number ?? ''}
        subtitle={t('Reservation Details')}
        footer={selected && <>
          {canConfirmReservation(permissions, selected.status) && (
            <button onClick={() => handleConfirm(selected)} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-60 transition-colors">
              <CheckCircleIcon className="w-4 h-4" /> {t('Confirm')}
            </button>
          )}
          {canCheckInReservation(permissions, selected.status) && (
            <button onClick={() => openCheckin(selected)} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 transition-colors">
              <ArrowRightCircleIcon className="w-4 h-4" /> {t('Check In')}
            </button>
          )}
          {canCheckOutReservation(permissions, selected.status) && (
            <button onClick={() => setPanel('checkout')} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-60 transition-colors">
              <ArrowLeftCircleIcon className="w-4 h-4" /> {t('Check Out')}
            </button>
          )}
          {can('frontdesk.room_move') && selected.status === 'CHECKED_IN' && (
            <button onClick={() => setPanel('move')} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-slate-700 border border-slate-200 hover:bg-slate-50 disabled:opacity-60 transition-colors">
              <ArrowsRightLeftIcon className="w-4 h-4" /> {t('Move room')}
            </button>
          )}
          {canReinstateReservation(permissions, selected.status) && (
            <button onClick={() => handleReinstate(selected)} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-60 transition-colors">
              <CheckCircleIcon className="w-4 h-4" /> {t('Reinstate')}
            </button>
          )}
          {canMarkNoShow(permissions, selected.status) && (
            <button onClick={() => setPendingAction({ kind: 'noshow', r: selected })} disabled={saving}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-orange-600 border border-orange-200 hover:bg-orange-50 disabled:opacity-60 transition-colors">
              <ClockIcon className="w-4 h-4" /> {t('No-Show')}
            </button>
          )}
          {canEditReservation(permissions, selected.status) && (
            <button onClick={() => router.push(`/reservations/${selected.id}/edit`)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-slate-700 border border-slate-200 hover:bg-slate-50 transition-colors">
              <PencilSquareIcon className="w-4 h-4" /> {t('Edit')}
            </button>
          )}
          {canCreate && !selected.booking && !selected.channel && ['PENDING', 'CONFIRMED', 'CHECKED_IN'].includes(selected.status) && (
            <button onClick={() => setPanel('more')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-slate-700 border border-slate-200 hover:bg-slate-50 transition-colors">
              <PlusIcon className="w-4 h-4" /> {t('Add another room')}
            </button>
          )}
          {canCancelReservation(permissions, selected.status) && (
            <button onClick={() => openCancel(selected)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-red-600 border border-red-200 hover:bg-red-50 transition-colors">
              <XCircleIcon className="w-4 h-4" /> {t('Cancel')}
            </button>
          )}
          <button onClick={closePanel} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Close')}
          </button>
        </>}
      >
        {selected && <>
          <div className="flex items-center gap-3">
            <StatusBadge status={selected.status} />
            <span className="text-sm text-slate-500">{t(SOURCE_OPTIONS.find((o) => o.value === selected.source)?.label ?? tCode(selected.source))}</span>
            {selected.channel_name && (
              <span className="inline-flex items-center rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-semibold text-brand-700 ring-1 ring-brand-200">
                {t('via {name}', { name: selected.channel_name })}
              </span>
            )}
          </div>
          {selected.external_id && (
            <p className="text-xs text-slate-500">
              {tNodes('Booking number at {channel}: {number}', {
                channel: selected.channel_name ?? t('the booking site'),
                number: <span className="font-mono font-semibold text-slate-700">{selected.external_id}</span>,
              })}
            </p>
          )}

          {selected.booking && (
            <Link href={`/reservations/bookings/${selected.booking.id}`}
              className="flex items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 px-4 py-3 text-sm hover:bg-brand-100">
              <span>{t('Part of booking {code}, {count} rooms', { code: selected.booking.code, count: selected.booking.rooms })}</span>
              <span className="shrink-0 font-semibold text-brand-700">{t('See all rooms')}</span>
            </Link>
          )}
          {selected.group && (
            <Link href={`/reservations/groups/${selected.group.id}`}
              className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm hover:bg-slate-50">
              <span>{t('Group {name}', { name: selected.group.name })}</span>
              <span className="shrink-0 font-semibold text-brand-700">{t('Open group')}</span>
            </Link>
          )}

          <DetailSection title={t('Guest')} rows={[
            [t('Name'), `${selected.guest?.first_name ?? ''} ${selected.guest?.last_name ?? ''}`.trim()],
            ...(selected.guest?.email ? [[t('Email'), selected.guest.email] as [string, React.ReactNode]] : []),
            ...(selected.guest?.phone ? [[t('Phone'), selected.guest.phone] as [string, React.ReactNode]] : []),
            ...(selected.guest?.nationality ? [[t('Nationality'), selected.guest.nationality] as [string, React.ReactNode]] : []),
          ]} />

          <DetailSection title={t('Stay')} rows={[
            [t('Check-in'), showDate(parseISO(selected.check_in_date))],
            [t('Check-out'), showDate(parseISO(selected.check_out_date))],
            [t('Nights'), selected.nights],
            [t('Adults'), selected.adults],
            [t('Children'), selected.children],
          ]} />

          {/* Rooms */}
          {(selected.rooms?.length > 0 || selected.assigned_room_number) && (
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Rooms')}</p>
              <div className="bg-slate-50 rounded-xl divide-y divide-slate-100">
                {selected.rooms?.length > 0 ? selected.rooms.map(room => (
                  <div key={room.id} className="px-4 py-2.5 flex justify-between items-center gap-4">
                    <div>
                      <p className="text-sm font-semibold text-slate-700">{room.room_type_name ?? t('Room')}</p>
                      {(room.room_number || selected.assigned_room_number) && (
                        <p className="text-xs text-emerald-600 font-semibold">{t('Room {number}', { number: room.room_number ?? selected.assigned_room_number })}</p>
                      )}
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-slate-800">{formatMoney(room.total_rate)}</p>
                      <p className="text-xs text-slate-500">
                        {new Set(room.nightly_rates?.map(n => n.rate)).size > 1
                          ? t('on average {amount} per night', { amount: formatMoney(room.rate_per_night) })
                          : t('{amount} per night', { amount: formatMoney(room.rate_per_night) })}
                      </p>
                    </div>
                  </div>
                )) : (
                  /* Fallback: no ReservationRoom records but we know the assigned room */
                  <div className="px-4 py-2.5">
                    <p className="text-sm font-semibold text-slate-700">{t('Assigned Room')}</p>
                    <p className="text-xs text-emerald-600 font-semibold">{t('Room {number}', { number: selected.assigned_room_number })}</p>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* Financial */}
          <div className="bg-brand-50 rounded-xl px-4 py-3 flex justify-between items-center">
            <span className="text-sm text-slate-600">{t('Total before tax')}</span>
            <span className="text-xl font-bold text-slate-900">{formatMoney(selected.total_amount)}</span>
          </div>

          {/* Special requests */}
          {selected.special_requests && (
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Special Requests')}</p>
              <p className="text-sm text-slate-600 bg-amber-50 rounded-xl px-4 py-3">{selected.special_requests}</p>
            </section>
          )}

          {/* Assigned room (once checked in) */}
          {selected.assigned_room_number && (
            <div className="bg-emerald-50 rounded-xl px-4 py-3 flex justify-between items-center">
              <span className="text-xs font-semibold text-emerald-700 uppercase tracking-wide">{t('Assigned Room')}</span>
              <span className="font-bold text-emerald-800 text-sm">{t('Room {number}', { number: selected.assigned_room_number })}</span>
            </div>
          )}

          {can('frontdesk.view') && ['CHECKED_IN', 'CHECKED_OUT'].includes(selected.status) && <RoomMoves reservationId={selected.id} />}

          {/* Staff activity */}
          {(selected.created_by_name || selected.modified_by_name || selected.cancelled_by_name ||
            selected.checked_in_by_name || selected.checked_out_by_name) && (
            <DetailSection title={t('Staff Activity')} rows={[
              ...(selected.created_by_name ? [[t('Created by'), selected.created_by_name] as [string, React.ReactNode]] : []),
              ...(selected.modified_by_name && ['CONFIRMED', 'NO_SHOW'].includes(selected.status)
                ? [[selected.status === 'CONFIRMED' ? t('Confirmed by') : t('Marked no-show by'), selected.modified_by_name] as [string, React.ReactNode]]
                : []),
              ...(selected.checked_in_by_name ? [[t('Checked in by'), selected.checked_in_by_name] as [string, React.ReactNode]] : []),
              ...(selected.checked_out_by_name ? [[t('Checked out by'), selected.checked_out_by_name] as [string, React.ReactNode]] : []),
              ...(selected.cancelled_by_name ? [[t('Cancelled by'), selected.cancelled_by_name] as [string, React.ReactNode]] : []),
            ]} />
          )}

          {user?.restaurant_link && selected.status === 'CHECKED_IN' && can('frontdesk.view') && (
            <StayRoomCharges reservationId={selected.id} />
          )}

          <GuestEmails reservationId={selected.id} status={selected.status} canSend={permissions.has('reservations.edit')} />

          <DetailSection title={t('Booking')} rows={[
            [t('Booked on'), showDate(hotelTime(selected.created_at), true)],
          ]} />
        </>}
      </SlideOver>

      {panel === 'move' && selected && (
        <RoomMovePanel of={{ reservation: selected.id }} onClose={closePanel}
          onMoved={(text) => { closePanel(); showToast(text); loadAll(); }} />
      )}

      {/* ── CHECK-IN slide-over ── */}
      <SlideOver
        open={panel === 'checkin' && !!selected}
        onClose={closePanel}
        icon={ArrowRightCircleIcon}
        title={t('Check In Guest')}
        subtitle={selected?.confirmation_number}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} onSave={handleCheckin}
          disabled={!checkInRoomId} saveLabel={t('Confirm Check-In')} savingLabel={t('Checking in…')} />}
      >
        {selected && <>
          <DetailSection title={t('Reservation')} rows={[
            [t('Guest'), `${selected.guest?.first_name ?? ''} ${selected.guest?.last_name ?? ''}`.trim()],
            [t('Check-in'), showDate(parseISO(selected.check_in_date))],
            [t('Check-out'), showDate(parseISO(selected.check_out_date))],
            [t('Nights'), selected.nights],
            [t('Room type'), selected.rooms?.[0]?.room_type_name ?? '—'],
          ]} />

          <FormSection title={t('Room Assignment')}>
            <div>
              <label className={labelClass}>
                {t('Assign Room')} <span className="text-red-500">*</span>
              </label>
              {(() => {
                const reservedTypeId = selected.rooms?.[0]?.room_type ?? null;
                const available = rooms.filter(r =>
                  ['VC', 'VD'].includes(r.status) &&
                  (reservedTypeId === null || r.room_type === reservedTypeId)
                );
                const allAvailable = rooms.filter(r => ['VC', 'VD'].includes(r.status));
                return available.length === 0 ? (
                  <div className="space-y-2">
                    <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                      {tNodes('No vacant rooms of type {type}.', { type: <strong>{selected.rooms?.[0]?.room_type_name ?? t('reserved type')}</strong> })}
                    </p>
                    {allAvailable.length > 0 && (
                      <>
                        <p className="text-xs text-gray-500">{t('You can assign a different room type if needed:')}</p>
                        <select
                          value={checkInRoomId}
                          onChange={e => setCheckInRoomId(e.target.value)}
                          className={clsx(inputClass, 'border-amber-300')}
                        >
                          <option value="">{t('— Select a room —')}</option>
                          {allAvailable.map(r => (
                            <option key={r.id} value={r.id}>
                              {roomLabel(r)}
                            </option>
                          ))}
                        </select>
                      </>
                    )}
                  </div>
                ) : (
                  <select
                    value={checkInRoomId}
                    onChange={e => setCheckInRoomId(e.target.value)}
                    className={inputClass}
                  >
                    <option value="">{t('— Select a room —')}</option>
                    {available.map(r => (
                      <option key={r.id} value={r.id}>
                        {roomLabel(r)}
                      </option>
                    ))}
                  </select>
                );
              })()}
            </div>
          </FormSection>
        </>}
      </SlideOver>

      {/* ── CREATE slide-over ── */}
      <SlideOver
        open={panel === 'create'}
        onClose={closePanel}
        icon={CalendarDaysIcon}
        title={t('New Reservation')}
        subtitle={t('Fill in the details below')}
        onSubmit={handleCreate}
        wide
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Create Reservation')} savingLabel={t('Creating…')} />}
      >
        {formError && (
          <div className="bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg px-4 py-3">
            {formError}
          </div>
        )}

        {formGroup && (
          <p role="note" className="rounded-lg bg-brand-50 px-4 py-3 text-sm text-brand-800">
            {t('For the group {name}: the rooms are taken from those kept for it.', { name: formGroup.name })}
          </p>
        )}

        <FormSection title={t('Guest')}>
          {createDenied.length > 0 && (
            <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              {deniedLookupMessage(createDenied)}
            </p>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className={labelClass} htmlFor="new-guest">{t('Guest')} <span className="text-red-500">*</span></label>
              <select id="new-guest" name="guest_id" value={form.guest_id} onChange={fc} className={inputClass}>
                <option value="">{t('— Select guest —')}</option>
                {guests.map(g => (
                  <option key={g.id} value={g.id}>
                    {g.first_name} {g.last_name}{g.phone ? ` · ${g.phone}` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className={labelClass} htmlFor="new-source">{t('Booking Source')}</label>
              <select id="new-source" name="source" value={form.source} onChange={fc} className={inputClass}>
                {SOURCE_OPTIONS.map(o => <option key={o.value} value={o.value}>{t(o.label)}</option>)}
              </select>
            </div>
          </div>
        </FormSection>

        <FormSection title={t('Stay Dates')}>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass} htmlFor="new-in">{t('Check-in')} <span className="text-red-500">*</span></label>
              <input id="new-in" type="date" name="check_in_date" value={form.check_in_date} min={today} onChange={fc} className={inputClass} />
            </div>
            <div>
              <label className={labelClass} htmlFor="new-out">{t('Check-out')} <span className="text-red-500">*</span></label>
              <input id="new-out" type="date" name="check_out_date" value={form.check_out_date} min={form.check_in_date || today} onChange={fc} className={inputClass} />
            </div>
          </div>
        </FormSection>

        <FormSection title={t('Rooms')}>
          <RoomLines rooms={formRooms} onChange={setFormRooms} checkIn={form.check_in_date} checkOut={form.check_out_date}
            detailed={!!formGroup} agreedRate={Number(formGroup?.group_rate) > 0 ? formGroup!.group_rate : undefined}
            roomTypes={roomTypes.map((rt) => {
              const kept = formGroup?.rooms.find((r) => r.room_type === rt.id);
              return { ...rt, note: kept ? t('{count} kept for the group', { count: kept.left }) : undefined };
            })} />
        </FormSection>

        <FormSection title={t('Notes')}>
          <div>
            <label className={labelClass}>{t('Special Requests')}</label>
            <textarea name="special_requests" value={form.special_requests} onChange={fc} rows={3}
              placeholder={t('Late check-out, extra pillows, accessibility needs…')}
              className={clsx(inputClass, 'resize-none')} />
          </div>
        </FormSection>
      </SlideOver>

      {/* ── CANCEL slide-over (has an optional reason field, so it is a panel rather than a ConfirmDialog) ── */}
      <SlideOver
        open={panel === 'cancel' && !!selected}
        onClose={closePanel}
        icon={XCircleIcon}
        title={t('Cancel Reservation')}
        subtitle={selected?.confirmation_number}
        footer={<>
          <button type="button" onClick={closePanel} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Go Back')}
          </button>
          <button type="button" onClick={handleCancel} disabled={saving}
            className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60">
            {saving ? t('Cancelling…') : t('Confirm Cancellation')}
          </button>
        </>}
      >
        {selected && <>
          <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-800">
            <p className="font-semibold">{t('You are about to cancel this reservation.')}</p>
            <p className="mt-1 text-red-600">{t('This action cannot be undone.')}</p>
          </div>

          <DetailSection title={t('Reservation')} rows={[
            [t('Guest'), `${selected.guest?.first_name ?? ''} ${selected.guest?.last_name ?? ''}`.trim()],
            [t('Check-in'), showDate(parseISO(selected.check_in_date))],
            [t('Check-out'), showDate(parseISO(selected.check_out_date))],
            [t('Total'), formatMoney(selected.total_amount)],
          ]} />

          <FormSection title={t('Reason')}>
            <div>
              <label className={labelClass}>{t('Cancellation Reason')} <span className="text-gray-400 font-normal">{t('(optional)')}</span></label>
              <textarea
                value={cancelReason}
                onChange={e => setCancelReason(e.target.value)}
                rows={3}
                placeholder={t('e.g. Guest changed travel plans…')}
                className={clsx(inputClass, 'resize-none')}
              />
            </div>
          </FormSection>
        </>}
      </SlideOver>

      {panel === 'more' && selected && (
        <AddRoomsPanel reservation={selected} groupId={selected.group?.id} roomTypes={roomTypes} onClose={() => setPanel('view')}
          onDone={(made) => router.push(`/reservations/bookings/${made.booking!.id}`)} />
      )}

      {/* ── Check-out ── */}
      {panel === 'checkout' && selected && (
        <CheckOutPanel
          key={selected.id}
          reservationId={selected.id}
          guestName={`${selected.guest?.first_name ?? ''} ${selected.guest?.last_name ?? ''}`.trim()}
          onClose={closePanel}
          onDone={(message) => { showToast(message); done(); }}
        />
      )}

      {/* ── No-show confirmation ── */}
      <ConfirmDialog
        open={!!pendingAction}
        title={t('Mark as No-Show')}
        confirmLabel={t('Mark No-Show')}
        busy={saving}
        message={pendingAction && (
          tNodes('Mark {name} as no-show?', { name: <span className="font-semibold text-slate-700">{pendingAction.r.guest?.first_name} {pendingAction.r.guest?.last_name}</span> })
        )}
        onConfirm={() => { if (pendingAction) handleNoShow(pendingAction.r); }}
        onCancel={() => setPendingAction(null)}
      />
    </Layout>
  );
}
