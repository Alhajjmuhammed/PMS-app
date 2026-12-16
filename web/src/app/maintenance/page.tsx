'use client';

import { useEffect, useState, useCallback, useMemo } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import api from '@/lib/api';
import { RoomChoice, loadRoomChoices, roomChoiceLabel } from '@/lib/roomChoices';
import { canWorkOnMtRequest } from '@/lib/objectRules';
import clsx from 'clsx';
import {
  PlusIcon,
  CheckCircleIcon,
  PlayIcon,
  WrenchScrewdriverIcon,
  ClockIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  UserPlusIcon,
  EyeIcon,
  PauseIcon,
  ArrowPathIcon,
  HandRaisedIcon,
  InboxArrowDownIcon,
  Squares2X2Icon,
  XCircleIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, DetailSection, Toast,
  btnPrimary, labelClass, inputClass, thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import { hotelTime, parseLocalDate } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

// ── Types ─────────────────────────────────────────────────────────────────────
interface MaintenanceRequest {
  id: number;
  request_number: string;
  property: number;
  room: number | null;
  room_number: string | null;
  location: string;
  request_type: string;
  priority: string;
  status: string;
  title: string;
  description: string;
  assigned_to: number | null;
  assigned_to_name: string | null;
  assigned_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  resolution_notes: string;
  parts_cost: string;
  labor_hours: string;
  reported_by: number;
  reported_by_name: string | null;
  logs: any[];
  total_cost: number;
  duration_hours: number | null;
  is_overdue: boolean;
  created_at: string;
}

interface DashboardStats {
  pending_requests: number;
  assigned_requests: number;
  in_progress_requests: number;
  completed_today: number;
  emergency_requests: number;
  overdue_requests: number;
  pool_requests: number;
}

/** /maintenance/assignable-staff/ */
interface StaffProfile { id: number; name: string; email: string; role: string; }

// ── Constants ─────────────────────────────────────────────────────────────────
const REQUEST_TYPES = [
  { value: 'ELECTRICAL', label: msg('Electrical') },
  { value: 'PLUMBING',   label: msg('Plumbing')   },
  { value: 'HVAC',       label: 'HVAC'        },
  { value: 'FURNITURE',  label: msg('Furniture')  },
  { value: 'APPLIANCE',  label: msg('Appliance')  },
  { value: 'STRUCTURAL', label: msg('Structural') },
  { value: 'GENERAL',    label: msg('General')    },
  { value: 'PREVENTIVE', label: msg('Preventive') },
];
const PRIORITIES = [
  { value: 'LOW',       label: msg('Low')       },
  { value: 'MEDIUM',    label: msg('Medium')    },
  { value: 'HIGH',      label: msg('High')      },
  { value: 'EMERGENCY', label: msg('Emergency') },
];
const STATUSES = [
  { value: 'PENDING',     label: msg('Pending')     },
  { value: 'ASSIGNED',    label: msg('Assigned')    },
  { value: 'IN_PROGRESS', label: msg('In Progress') },
  { value: 'ON_HOLD',     label: msg('On Hold')     },
  { value: 'COMPLETED',   label: msg('Completed')   },
  { value: 'CANCELLED',   label: msg('Cancelled')   },
];

const PRIORITY_COLORS: Record<string, string> = {
  LOW:       'bg-slate-100 text-slate-600',
  MEDIUM:    'bg-blue-100 text-blue-700',
  HIGH:      'bg-orange-100 text-orange-700',
  EMERGENCY: 'bg-red-100 text-red-700',
};
const STATUS_COLORS: Record<string, string> = {
  PENDING:     'bg-amber-100 text-amber-700',
  ASSIGNED:    'bg-blue-100 text-blue-700',
  IN_PROGRESS: 'bg-indigo-100 text-indigo-700',
  ON_HOLD:     'bg-slate-100 text-slate-500',
  COMPLETED:   'bg-emerald-100 text-emerald-700',
  CANCELLED:   'bg-red-100 text-red-600',
};

function pColor(p: string) { return PRIORITY_COLORS[p] ?? 'bg-slate-100 text-slate-600'; }
function sColor(s: string) { return STATUS_COLORS[s]   ?? 'bg-slate-100 text-slate-600'; }

function choiceLabel(arr: { value: string; label: string }[], val: string) {
  return t(arr.find((x) => x.value === val)?.label ?? val);
}
function formatDate(s: string | null) {
  if (!s) return '—';
  return parseLocalDate(s).toLocaleDateString(dateLocale(), { month: 'short', day: 'numeric', year: 'numeric' });
}
function formatDateTime(s: string | null) {
  if (!s) return '—';
  return hotelTime(s).toLocaleString(dateLocale(), { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

const EMPTY_FORM = {
  room: '',
  location: '',
  title: '',
  request_type: 'GENERAL',
  priority: 'MEDIUM',
  description: '',
  assign_to: '',   // '' = post to pool; a user ID = direct assign
};

// ── Pagination ─────────────────────────────────────────────────────────────────
function Pagination({ total, safePage, perPage, totalPages, onPageChange, onPerPageChange }: any) {
  if (total === 0) return null;
  const start = (safePage - 1) * perPage + 1;
  const end = Math.min(safePage * perPage, total);
  return (
    <div className="flex items-center justify-between flex-wrap gap-3 pt-2 px-2">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <span>{t('Rows:')}</span>
        <select value={perPage} onChange={(e) => onPerPageChange(Number(e.target.value))}
          className="border border-slate-200 rounded-lg px-2 py-1 text-sm text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-brand-300">
          {[10, 20, 50].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-sm text-slate-500">{t('{start}–{end} of {total}', { start, end, total })}</span>
        <div className="flex items-center gap-1">
          <button aria-label={t('Previous page')} onClick={() => onPageChange(Math.max(1, safePage - 1))} disabled={safePage === 1}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-30">
            <ChevronLeftIcon className="w-4 h-4" />
          </button>
          <button aria-label={t('Next page')} onClick={() => onPageChange(Math.min(totalPages, safePage + 1))} disabled={safePage === totalPages}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 disabled:opacity-30">
            <ChevronRightIcon className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

const STATUS_TAB_ICONS: Record<string, React.ComponentType<React.SVGProps<SVGSVGElement>>> = {
  PENDING:     ClockIcon,
  ASSIGNED:    UserPlusIcon,
  IN_PROGRESS: PlayIcon,
  ON_HOLD:     PauseIcon,
  COMPLETED:   CheckCircleIcon,
  CANCELLED:   XCircleIcon,
};

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function MaintenancePage() {
  const { can, user, permissions } = useAuth();
  const canView   = can('maintenance.view');    // list, dashboard
  const canReport = can('maintenance.report');  // new request
  // Without maintenance.supervise only one's own requests and the open pool (server: api/object_perms.py).
  const canWorkOn = (r: { assigned_to: number | null; reported_by?: number | null }, action: 'take' | 'work' = 'work') =>
    canWorkOnMtRequest(permissions, user?.id, r, action);
  const canAssign = can('maintenance.assign');  // assign to a technician, resolve

  // ── State ──────────────────────────────────────────────────────────────────
  const [requests, setRequests] = useState<MaintenanceRequest[]>([]);
  const [stats, setStats]       = useState<DashboardStats | null>(null);
  const [rooms, setRooms]       = useState<RoomChoice[]>([]);
  const [roomsUnavailable, setRoomsUnavailable] = useState(false);
  const [staff, setStaff]       = useState<StaffProfile[]>([]);
  const [loading, setLoading]   = useState(true);

  const [statusFilter,   setStatusFilter]   = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');
  const [page,    setPage]    = useState(1);
  const [perPage, setPerPage] = useState(10);

  const [showCreate, setShowCreate] = useState(false);
  const [form,       setForm]       = useState(EMPTY_FORM);
  const [saving,     setSaving]     = useState(false);

  const [viewReq,   setViewReq]   = useState<MaintenanceRequest | null>(null);
  const [assignTo,  setAssignTo]  = useState('');
  const [notesMode, setNotesMode] = useState<'complete' | 'resolve' | null>(null);
  const [notes,     setNotes]     = useState('');
  const [acting,    setActing]    = useState(false);

  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  // ── Load data ──────────────────────────────────────────────────────────────
  const asking = useLatest();
  const loadData = useCallback(async () => {
    const current = asking();
    if (!canView) { setLoading(false); return; }
    setLoading(true);
    try {
      const params: any = {};
      if (statusFilter)   params.status   = statusFilter;
      if (priorityFilter) params.priority = priorityFilter;
      const [rRes, sRes] = await Promise.all([
        api.get('/api/v1/maintenance/requests/', { params }),
        api.get('/api/v1/maintenance/dashboard/'),
      ]);
      if (!current()) return;
      const data = rRes.data?.results ?? rRes.data;
      setRequests(Array.isArray(data) ? data : []);
      setStats(sRes.data);
    } catch (err) {
      if (current()) showToast(apiErrorMessage(err, t('Failed to load requests')), false);
    } finally {
      if (current()) setLoading(false);
    }
  }, [statusFilter, priorityFilter, canView, asking]);

  useEffect(() => { loadData(); }, [loadData]);
  useEffect(() => { setPage(1); }, [statusFilter, priorityFilter]);

  // Rooms for the New Request form; staff only for those who assign (and may read staff).
  // Rooms come from /rooms/choices/ (no rooms.view needed; lib/roomChoices.ts).
  const loadRooms = canReport;
  const canReadRooms = can('rooms.view');
  const loadStaff = canAssign;
  useEffect(() => {
    if (!loadRooms && !loadStaff) return;
    Promise.all([
      loadRooms ? loadRoomChoices(canReadRooms) : Promise.resolve(null),
      loadStaff
        ? api.get('/api/v1/maintenance/assignable-staff/').catch(() => null)
        : Promise.resolve(null),
    ]).then(([rc, sR]) => {
      if (rc) { setRooms(rc.rooms); setRoomsUnavailable(rc.source === 'none'); }
      if (sR) { const d = sR.data?.results ?? sR.data; setStaff(Array.isArray(d) ? d : []); }
    });
  }, [loadRooms, loadStaff, canReadRooms]);

  // /maintenance?new=1 (from /maintenance/new or quick actions) opens the New Request form.
  useEffect(() => {
    if (canReport && new URLSearchParams(window.location.search).get('new') === '1') setShowCreate(true);
  }, [canReport]);

  // /maintenance?view=<id> (from /maintenance/<id>, e.g. a notification) opens that request.
  useEffect(() => {
    const id = Number(new URLSearchParams(window.location.search).get('view'));
    if (!id || !canView) return;
    api.get(`/api/v1/maintenance/requests/${id}/`).then((r) => openView(r.data),
      (err) => showToast(err?.response?.status === 404 ? t('Maintenance request not found') : apiErrorMessage(err, t('Failed to load requests')), false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canView]);

  // ── Pagination ─────────────────────────────────────────────────────────────
  const totalPages = Math.max(1, Math.ceil(requests.length / perPage));
  const safePage   = Math.min(page, totalPages);
  const paginated  = useMemo(
    () => requests.slice((safePage - 1) * perPage, safePage * perPage),
    [requests, safePage, perPage],
  );

  // ── Actions ────────────────────────────────────────────────────────────────
  const openView = (req: MaintenanceRequest) => {
    setViewReq(req);
    setAssignTo('');
    setNotesMode(null);
    setNotes('');
  };

  const refreshView = async (id: number) => {
    try {
      const r = await api.get(`/api/v1/maintenance/requests/${id}/`);
      setViewReq(r.data);
    } catch {}
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload: any = { ...form };
      if (!payload.room)      delete payload.room;
      if (!payload.location)  delete payload.location;
      if (!payload.assign_to || !canAssign) delete payload.assign_to;
      else                    payload.assigned_to = Number(payload.assign_to);
      delete payload.assign_to;
      await api.post('/api/v1/maintenance/requests/', payload);
      showToast(payload.assigned_to ? t('Request created & assigned') : canView ? t('Request posted to pool') : t('Request sent to maintenance'));
      setShowCreate(false);
      setForm(EMPTY_FORM);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to create request')), false);
    } finally { setSaving(false); }
  };

  const handleClaim = async (req: MaintenanceRequest) => {
    setActing(true);
    try {
      await api.post(`/api/v1/maintenance/requests/${req.id}/claim/`, {});
      showToast(t('Task claimed — it\'s yours!'));
      if (viewReq?.id === req.id) await refreshView(req.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Could not claim — try refreshing')), false);
    } finally { setActing(false); }
  };

  const handleStart = async (req: MaintenanceRequest) => {
    setActing(true);
    try {
      await api.post(`/api/v1/maintenance/requests/${req.id}/start/`, {});
      showToast(t('Request started — good luck!'));
      await refreshView(req.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to start request')), false);
    } finally { setActing(false); }
  };

  const handleOnHold = async (req: MaintenanceRequest) => {
    setActing(true);
    try {
      await api.post(`/api/v1/maintenance/requests/${req.id}/on-hold/`, {});
      showToast(t('Request put on hold'));
      if (viewReq?.id === req.id) await refreshView(req.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to put on hold')), false);
    } finally { setActing(false); }
  };

  const handleResume = async (req: MaintenanceRequest) => {
    setActing(true);
    try {
      await api.post(`/api/v1/maintenance/requests/${req.id}/resume/`, {});
      showToast(t('Request resumed'));
      if (viewReq?.id === req.id) await refreshView(req.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to resume request')), false);
    } finally { setActing(false); }
  };

  const handleAssign = async () => {
    if (!viewReq || !assignTo) return;
    setActing(true);
    try {
      await api.post(`/api/v1/maintenance/requests/${viewReq.id}/assign/`, { assigned_to: Number(assignTo) });
      showToast(t('Assigned successfully'));
      setAssignTo('');
      await refreshView(viewReq.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to assign')), false);
    } finally { setActing(false); }
  };

  const handleNotesSubmit = async () => {
    if (!viewReq || !notes.trim()) { showToast(t('Please enter resolution notes'), false); return; }
    setActing(true);
    try {
      // Both "complete" and "resolve" go through the complete action; the
      // request's status cannot be set directly through the API.
      await api.post(`/api/v1/maintenance/requests/${viewReq.id}/complete/`, { resolution_notes: notes.trim() });
      showToast(notesMode === 'resolve' ? t('Request resolved') : t('Request completed'));
      setNotesMode(null);
      setNotes('');
      await refreshView(viewReq.id);
      loadData();
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to update request')), false);
    } finally { setActing(false); }
  };

  // ── Render ─────────────────────────────────────────────────────────────────
  const closeView = () => { setViewReq(null); setNotesMode(null); };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={WrenchScrewdriverIcon}
          title={t('Maintenance')}
          subtitle={!canView
            ? t('Report a problem to the maintenance team')
            : (requests.length !== 1 ? t('{count} requests', { count: requests.length }) : t('{count} request', { count: requests.length }))}
          actions={canReport && (
            <button onClick={() => setShowCreate(true)} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" />
              {t('New Request')}
            </button>
          )}
        />

        {!canView && (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 max-w-xl">
            <p className="text-sm font-semibold text-slate-800">{t('Something broken or not working?')}</p>
            <p className="text-sm text-slate-500 mt-1">
              {t('You can report problems to the maintenance team. Following up the requests is done by maintenance staff.')}
            </p>
            <button onClick={() => setShowCreate(true)} className={clsx(btnPrimary, 'mt-4')}>
              <PlusIcon className="w-4 h-4" />
              {t('New Request')}
            </button>
          </div>
        )}

        {canView && <>
        {/* Stats */}
        {stats && (
          <StatGrid>
            <StatCard label={canAssign ? t('In Pool') : t('In Pool (Available)')} value={stats.pool_requests} tone="violet" />
            <StatCard label={t('Pending')}     value={stats.pending_requests}     tone="amber" />
            <StatCard label={t('Assigned')}    value={stats.assigned_requests}    tone="brand" />
            <StatCard label={t('In Progress')} value={stats.in_progress_requests} tone="brand" />
            <StatCard label={t('Done Today')}  value={stats.completed_today}      tone="green" />
            <StatCard label={t('Emergency')}   value={stats.emergency_requests}   tone="red" />
            <StatCard label={t('Overdue')}     value={stats.overdue_requests}     tone="amber" />
          </StatGrid>
        )}

        {/* Status tabs */}
        <Tabs
          active={statusFilter}
          onChange={setStatusFilter}
          tabs={[
            { key: '', label: t('All'), icon: Squares2X2Icon },
            ...STATUSES.map((s) => ({ key: s.value, label: t(s.label), icon: STATUS_TAB_ICONS[s.value] })),
          ]}
        />

        {/* Priority filter */}
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider mr-1">{t('Priority')}</span>
          {[{ value: '', label: t('All') }, ...PRIORITIES].map((p) => (
            <button key={p.value || 'all'} type="button" onClick={() => setPriorityFilter(p.value)}
              className={clsx(
                'px-3 py-1 rounded-full text-xs font-semibold border transition-colors',
                priorityFilter === p.value
                  ? 'bg-brand-600 border-brand-600 text-white'
                  : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50',
              )}>
              {t(p.label)}
            </button>
          ))}
          {(statusFilter || priorityFilter) && (
            <button onClick={() => { setStatusFilter(''); setPriorityFilter(''); }}
              className="text-xs text-slate-500 hover:text-slate-700 underline ml-1">
              {t('Clear')}
            </button>
          )}
          <span className="text-xs text-slate-400 ml-auto">{(requests.length !== 1 ? t('{count} requests', { count: requests.length }) : t('{count} request', { count: requests.length }))}</span>
        </div>

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : requests.length === 0 ? (
          <EmptyState icon={WrenchScrewdriverIcon} title={t('No maintenance requests found')} />
        ) : (
          <>
            <TableCard>
              <table className="table-actions w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Ref #')}</th>
                    <th className={thClass}>{t('Title')}</th>
                    <th className={clsx(thClass, 'hidden sm:table-cell')}>{t('Room / Location')}</th>
                    <th className={clsx(thClass, 'hidden md:table-cell')}>{t('Type')}</th>
                    <th className={thClass}>{t('Priority')}</th>
                    <th className={thClass}>{t('Status')}</th>
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>{t('Assigned To')}</th>
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>{t('Date')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Actions')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((req) => {
                    const isDone = req.status === 'COMPLETED' || req.status === 'CANCELLED';
                    return (
                      <tr key={req.id} className={clsx(trClass, 'cursor-pointer')} onClick={() => openView(req)}>
                        <td className={tdClass}>
                          <span className="whitespace-nowrap font-mono text-xs font-bold text-slate-700">{req.request_number}</span>
                        </td>
                        <td className={clsx(tdClass, 'font-medium text-slate-800 max-w-[200px]')}>
                          <span className="line-clamp-2 break-words" title={req.title}>{req.title}</span>
                          {req.assigned_to === null && req.status === 'PENDING' && (
                            <span className="inline-block text-[10px] font-bold px-1.5 py-0.5 rounded-full bg-violet-100 text-violet-700">{t('POOL')}</span>
                          )}
                        </td>
                        <td className={clsx(tdClass, 'text-slate-500 text-xs hidden sm:table-cell')}>
                          {req.room_number ?? req.location ?? '—'}
                        </td>
                        <td className={clsx(tdClass, 'text-slate-500 text-xs hidden md:table-cell')}>
                          {choiceLabel(REQUEST_TYPES, req.request_type)}
                        </td>
                        <td className={tdClass}>
                          <span className={clsx('text-xs font-semibold px-2.5 py-0.5 rounded-full', pColor(req.priority))}>
                            {choiceLabel(PRIORITIES, req.priority)}
                          </span>
                        </td>
                        <td className={tdClass}>
                          <span className={clsx('text-xs font-semibold px-2.5 py-0.5 rounded-full', sColor(req.status))}>
                            {choiceLabel(STATUSES, req.status)}
                          </span>
                        </td>
                        <td className={clsx(tdClass, 'text-slate-500 text-xs hidden lg:table-cell')}>
                          {req.assigned_to_name ?? <span className="italic text-slate-400">{t('Unassigned')}</span>}
                        </td>
                        <td className={clsx(tdClass, 'text-xs text-slate-400 hidden lg:table-cell')}>{formatDate(req.created_at)}</td>
                        <td className={clsx(tdClass, 'text-right')}>
                          <div className="flex items-center justify-end gap-0.5" onClick={(e) => e.stopPropagation()}>
                            <button onClick={() => openView(req)} title={t('View')}
                              className="p-1.5 rounded-lg text-brand-500 hover:text-brand-700 hover:bg-brand-50 transition-colors">
                              <EyeIcon className="w-4 h-4" />
                            </button>
                            {canWorkOn(req, 'take') && !isDone && req.assigned_to === null && req.status === 'PENDING' && (
                              <button onClick={() => handleClaim(req)} title={t('Claim this task')}
                                className="p-1.5 rounded-lg text-violet-600 hover:bg-violet-50 transition-colors">
                                <HandRaisedIcon className="w-4 h-4" />
                              </button>
                            )}
                            {canWorkOn(req, 'take') && !isDone && req.status === 'ASSIGNED' && (
                              <button onClick={() => handleStart(req)} title={t('Start work')}
                                className="p-1.5 rounded-lg text-brand-500 hover:bg-brand-50 transition-colors">
                                <PlayIcon className="w-4 h-4" />
                              </button>
                            )}
                            {canWorkOn(req) && !isDone && req.status === 'IN_PROGRESS' && (
                              <>
                                <button onClick={() => handleOnHold(req)} title={t('Put On Hold')}
                                  className="p-1.5 rounded-lg text-amber-500 hover:bg-amber-50 transition-colors">
                                  <PauseIcon className="w-4 h-4" />
                                </button>
                                <button onClick={() => { openView(req); setNotesMode('complete'); }} title={t('Mark complete')}
                                  className="p-1.5 rounded-lg text-emerald-600 hover:bg-emerald-50 transition-colors">
                                  <CheckCircleIcon className="w-4 h-4" />
                                </button>
                              </>
                            )}
                            {canWorkOn(req) && !isDone && req.status === 'ON_HOLD' && (
                              <button onClick={() => handleResume(req)} title={t('Resume work')}
                                className="p-1.5 rounded-lg text-indigo-500 hover:bg-indigo-50 transition-colors">
                                <ArrowPathIcon className="w-4 h-4" />
                              </button>
                            )}
                            {canAssign && !isDone && (
                              <button onClick={() => { openView(req); }} title={t('Assign / Resolve')}
                                className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                                <UserPlusIcon className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </TableCard>
            <Pagination total={requests.length} safePage={safePage} perPage={perPage}
              totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}
        </>}

      </div>

      {/* ── Create Request Slide-over ─────────────────────────────────────── */}
      <SlideOver
        open={showCreate && canReport}
        onClose={() => setShowCreate(false)}
        icon={WrenchScrewdriverIcon}
        title={t('New Maintenance Request')}
        subtitle={t('Fill in the details below')}
        onSubmit={handleCreate}
        footer={<SlideOverActions
          onCancel={() => setShowCreate(false)}
          saving={saving}
          savingLabel={t('Creating…')}
          saveLabel={form.assign_to ? t('Create & Assign') : t('Post to Pool')}
        />}
      >
        <FormSection title={t('Location')}>
          <div>
            <label className={labelClass}>{t('Room')}</label>
            {roomsUnavailable ? (
              <p className="text-xs text-amber-700">
                {t('The room list is not available to you. Describe where the problem is in "Location" below (e.g. "Room 204, bathroom").')}
              </p>
            ) : (
              <select value={form.room} onChange={(e) => setForm((p) => ({ ...p, room: e.target.value }))} className={inputClass}>
                <option value="">{t('— No specific room —')}</option>
                {rooms.map((r) => <option key={r.id} value={r.id}>{roomChoiceLabel(r)}</option>)}
              </select>
            )}
          </div>
          <div>
            <label className={labelClass}>
              {t('Location')}{' '}<span className="font-normal text-gray-400">{t('(optional)')}</span>
            </label>
            <input type="text" value={form.location}
              onChange={(e) => setForm((p) => ({ ...p, location: e.target.value }))}
              placeholder={t('e.g. Lobby, Pool area, Parking...')}
              className={inputClass} />
          </div>
        </FormSection>

        <FormSection title={t('Request Details')}>
          <div>
            <label className={labelClass}>{t('Title *')}</label>
            <input type="text" required value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder={t('e.g. AC not cooling, Pipe leak...')}
              className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('Type *')}</label>
              <select required value={form.request_type}
                onChange={(e) => setForm((p) => ({ ...p, request_type: e.target.value }))}
                className={inputClass}>
                {REQUEST_TYPES.map((rt) => <option key={rt.value} value={rt.value}>{t(rt.label)}</option>)}
              </select>
            </div>
            <div>
              <label className={labelClass}>{t('Priority *')}</label>
              <select required value={form.priority}
                onChange={(e) => setForm((p) => ({ ...p, priority: e.target.value }))}
                className={inputClass}>
                {PRIORITIES.map((p) => <option key={p.value} value={p.value}>{t(p.label)}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className={labelClass}>{t('Description *')}</label>
            <textarea required rows={3} value={form.description}
              onChange={(e) => setForm((p) => ({ ...p, description: e.target.value }))}
              placeholder={t('Describe the issue in detail...')}
              className={clsx(inputClass, 'resize-none')} />
          </div>
        </FormSection>

        {canAssign && <FormSection title={t('Assignment')}>
          <div className="grid grid-cols-2 gap-2">
            <button type="button"
              onClick={() => setForm((p) => ({ ...p, assign_to: '' }))}
              className={clsx(
                'flex flex-col items-center gap-1.5 p-3 rounded-xl border-2 text-sm font-semibold transition-colors',
                form.assign_to === ''
                  ? 'border-violet-400 bg-violet-50 text-violet-700'
                  : 'border-gray-200 bg-white text-gray-500 hover:border-gray-300'
              )}>
              <InboxArrowDownIcon className="w-5 h-5" />
              {t('Post to Pool')}
              <span className="text-[10px] font-normal text-center leading-tight">{t('First available worker claims it')}</span>
            </button>
            <button type="button"
              onClick={() => setForm((p) => ({ ...p, assign_to: p.assign_to || (staff[0]?.id?.toString() ?? '') }))}
              className={clsx(
                'flex flex-col items-center gap-1.5 p-3 rounded-xl border-2 text-sm font-semibold transition-colors',
                form.assign_to !== ''
                  ? 'border-brand-400 bg-brand-50 text-brand-700'
                  : 'border-gray-200 bg-white text-gray-500 hover:border-gray-300'
              )}>
              <UserPlusIcon className="w-5 h-5" />
              {t('Assign Directly')}
              <span className="text-[10px] font-normal text-center leading-tight">{t('Pick a specific worker')}</span>
            </button>
          </div>
          {form.assign_to !== '' && (
            <select value={form.assign_to}
              onChange={(e) => setForm((p) => ({ ...p, assign_to: e.target.value }))}
              className={inputClass}>
              <option value="">{t('— Select maintenance staff —')}</option>
              {staff.map((s) => <option key={s.id} value={s.id}>{s.name || s.email}</option>)}
            </select>
          )}
        </FormSection>}
      </SlideOver>

      {/* ── View / Assign / Action Slide-over ────────────────────────────── */}
      <SlideOver
        open={!!viewReq}
        onClose={closeView}
        icon={WrenchScrewdriverIcon}
        title={viewReq?.title ?? ''}
        subtitle={<span className="font-mono">{viewReq?.request_number}</span>}
        footer={
          <button onClick={closeView} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Close')}
          </button>
        }
      >
        {viewReq && <>
          {/* Badges */}
          <div className="flex items-center gap-2 flex-wrap">
            <span className={clsx('text-xs font-semibold px-2.5 py-1 rounded-full', sColor(viewReq.status))}>
              {choiceLabel(STATUSES, viewReq.status)}
            </span>
            <span className={clsx('text-xs font-semibold px-2.5 py-1 rounded-full', pColor(viewReq.priority))}>
              {choiceLabel(PRIORITIES, viewReq.priority)}
            </span>
            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-600">
              {choiceLabel(REQUEST_TYPES, viewReq.request_type)}
            </span>
            {viewReq.is_overdue && (
              <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-red-100 text-red-700">{t('Overdue')}</span>
            )}
          </div>

          <DetailSection title={t('Request Info')} rows={[
            [t('Room'), viewReq.room_number ?? '—'],
            [t('Location'), viewReq.location || '—'],
            [t('Reported By'), viewReq.reported_by_name ?? '—'],
            [t('Assigned To'), viewReq.assigned_to_name ?? <span className="italic text-slate-400 font-normal">{t('Unassigned')}</span>],
          ]} />

          <DetailSection title={t('Timeline')} rows={[
            [t('Created'), formatDate(viewReq.created_at)],
            [t('Started'), formatDateTime(viewReq.started_at)],
            ...(viewReq.completed_at ? [[t('Completed'), formatDateTime(viewReq.completed_at)] as [string, string]] : []),
            ...(viewReq.duration_hours != null ? [[t('Duration'), `${viewReq.duration_hours}h`] as [string, string]] : []),
          ]} />

          {/* Description */}
          <section>
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Description')}</p>
            <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3 leading-relaxed">{viewReq.description}</p>
          </section>

          {/* Resolution notes */}
          {viewReq.resolution_notes && (
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Resolution Notes')}</p>
              <p className="text-sm text-emerald-700 bg-emerald-50 rounded-xl px-4 py-3 leading-relaxed">{viewReq.resolution_notes}</p>
            </section>
          )}

          {/* Assign section */}
          {canAssign && viewReq.status !== 'COMPLETED' && viewReq.status !== 'CANCELLED' && (
            <FormSection title={t('Assign to Staff')}>
              <div className="flex gap-2">
                <select value={assignTo} onChange={(e) => setAssignTo(e.target.value)} className={clsx(inputClass, 'flex-1')}>
                  <option value="">{t('— Select maintenance staff —')}</option>
                  {staff.map((s) => (
                    <option key={s.id} value={s.id}>{s.name || s.email}</option>
                  ))}
                </select>
                <button onClick={handleAssign} disabled={!assignTo || acting}
                  className="px-4 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-semibold transition-colors">
                  {acting ? '…' : t('Assign')}
                </button>
              </div>
            </FormSection>
          )}

          {/* Actions */}
          {viewReq.status !== 'COMPLETED' && viewReq.status !== 'CANCELLED' && (
            <div className="space-y-3">
              {canWorkOn(viewReq, 'take') && viewReq.assigned_to === null && viewReq.status === 'PENDING' && (
                <button onClick={() => handleClaim(viewReq)} disabled={acting}
                  className="w-full inline-flex items-center justify-center gap-2 bg-violet-600 hover:bg-violet-700 disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                  <HandRaisedIcon className="w-4 h-4" />
                  {acting ? t('Claiming…') : t('Claim This Task')}
                </button>
              )}
              {canWorkOn(viewReq, 'take') && viewReq.status === 'ASSIGNED' && (
                <button onClick={() => handleStart(viewReq)} disabled={acting}
                  className="w-full inline-flex items-center justify-center gap-2 bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                  <PlayIcon className="w-4 h-4" />
                  {acting ? t('Starting…') : t('Start Work')}
                </button>
              )}
              {canWorkOn(viewReq) && viewReq.status === 'IN_PROGRESS' && (
                <div className="grid grid-cols-2 gap-2">
                  <button onClick={() => handleOnHold(viewReq)} disabled={acting}
                    className="inline-flex items-center justify-center gap-2 bg-amber-700 hover:bg-amber-800 disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                    <PauseIcon className="w-4 h-4" />
                    {acting ? '…' : t('Put On Hold')}
                  </button>
                  {notesMode !== 'complete' && (
                    <button onClick={() => setNotesMode('complete')}
                      className="inline-flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                      <CheckCircleIcon className="w-4 h-4" />
                      {t('Mark Complete')}
                    </button>
                  )}
                </div>
              )}
              {canWorkOn(viewReq) && viewReq.status === 'ON_HOLD' && (
                <button onClick={() => handleResume(viewReq)} disabled={acting}
                  className="w-full inline-flex items-center justify-center gap-2 bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                  <ArrowPathIcon className="w-4 h-4" />
                  {acting ? t('Resuming…') : t('Resume Work')}
                </button>
              )}
              {canAssign && notesMode !== 'resolve' && (
                <button onClick={() => setNotesMode('resolve')}
                  className="w-full inline-flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                  <CheckCircleIcon className="w-4 h-4" />
                  {t('Resolve Request')}
                </button>
              )}

              {notesMode && (
                <div className="bg-slate-50 rounded-xl p-4 space-y-3">
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                    {notesMode === 'complete' ? t('Completion Notes') : t('Resolution Notes')}
                  </p>
                  <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)}
                    placeholder={t('Describe what was done to resolve this issue...')}
                    className={clsx(inputClass, 'resize-none')} />
                  <div className="flex gap-2">
                    <button onClick={handleNotesSubmit} disabled={acting}
                      className="flex-1 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors">
                      {acting ? t('Saving…') : notesMode === 'complete' ? t('Mark Complete') : t('Mark Resolved')}
                    </button>
                    <button onClick={() => { setNotesMode(null); setNotes(''); }}
                      className="px-4 py-2.5 rounded-lg border border-gray-200 bg-white text-sm font-semibold text-gray-600 hover:bg-gray-50">
                      {t('Cancel')}
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </>}
      </SlideOver>
    </Layout>
  );
}
