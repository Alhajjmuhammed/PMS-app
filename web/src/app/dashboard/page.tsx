'use client';

import { receivedHint } from '@/components/billing/RestaurantFigures';
import { useEffect, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { isRouteAllowed } from '@/lib/routes';
import api from '@/lib/api';
import { formatMoney } from '@/lib/format';
import Layout from '@/components/Layout';
import Link from 'next/link';
import clsx from 'clsx';
import {
  BuildingOfficeIcon,
  CalendarDaysIcon,
  UsersIcon,
  BanknotesIcon,
  WrenchScrewdriverIcon,
  SparklesIcon,
  PlusIcon,
  ArrowRightOnRectangleIcon,
  ArrowLeftOnRectangleIcon,
  ChartBarIcon,
  ShoppingCartIcon,
  MoonIcon,
  ClipboardDocumentListIcon,
  HomeIcon,
  GlobeAltIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, LoadingState, EmptyState, btnPrimary,
} from '@/components/ui';
import { hotelTime } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';

interface DashboardStats {
  total_rooms: number;
  occupied_rooms: number;
  available_rooms: number;
  occupancy_rate: number;
  total_reservations_today: number;
  check_ins_today: number;
  check_outs_today: number;
  revenue_today: number;
  money_received_today?: number;
  received_with_restaurant?: boolean;
  pending_maintenance: number;
  housekeeping_pending: number;
}

function getGreeting() {
  const h = hotelTime().getHours();
  if (h < 12) return t('Good morning');
  if (h < 17) return t('Good afternoon');
  if (h < 21) return t('Good evening');
  return t('Good night');
}



/* --- Quick Action ----------------------------------------- */
interface QuickActionProps {
  label: string;
  href: string;
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  /** Legacy tile colour – tiles now share the uniform Rooms-style look. */
  bg?: string;
  iconColor: string;
}

function QuickAction({ label, href, icon: Icon, iconColor }: QuickActionProps) {
  return (
    <Link
      href={href}
      className="flex flex-col items-center gap-3 py-5 px-3 rounded-xl text-sm transition-colors border border-slate-100 bg-slate-50/60 hover:bg-brand-50 hover:border-brand-200"
    >
      <div className={clsx('w-10 h-10 rounded-xl flex items-center justify-center', iconColor)}>
        <Icon className="w-5 h-5 text-white" />
      </div>
      <span className="text-center leading-tight text-slate-700 font-semibold text-xs">{label}</span>
    </Link>
  );
}

/* --- Section Header --------------------------------------- */
function SectionHeader({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-4">
      <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{title}</p>
      {sub && <p className="text-xs text-slate-400 mt-0.5">{sub}</p>}
    </div>
  );
}

const cardClass = 'bg-white rounded-2xl p-5 shadow-sm border border-slate-100';


function FrontOfficeOverview({
  stats, showRevenue, showMaintenance, showHousekeeping,
}: {
  stats: DashboardStats | null;
  showRevenue: boolean;
  showMaintenance: boolean;
  showHousekeeping: boolean;
}) {
  const occ = stats?.occupancy_rate ?? 0;
  return (
    <>
      <StatGrid>
        <StatCard label={t('Occupied Rooms')}   value={`${stats?.occupied_rooms ?? 0} / ${stats?.total_rooms ?? 0}`} hint={t('{available_rooms} available', { available_rooms: stats?.available_rooms ?? 0 })} tone="brand" />
        <StatCard label={t('Check-ins Today')}  value={stats?.check_ins_today ?? 0}          hint={t('{total_reservations_today} total reservations', { total_reservations_today: stats?.total_reservations_today ?? 0 })} tone="green" />
        <StatCard label={t('Check-outs Today')} value={stats?.check_outs_today ?? 0}         hint={t('Scheduled departures')} tone="amber" />
        {showRevenue
          ? <StatCard label={t('Revenue Today')} value={formatMoney(stats?.revenue_today ?? 0)} hint={receivedHint(formatMoney(stats?.money_received_today ?? 0), stats)} tone="violet" />
          : <StatCard label={t('Reservations')}  value={stats?.total_reservations_today ?? 0} hint={t('Today\'s bookings')} tone="violet" />}
      </StatGrid>

      <div className={clsx('grid grid-cols-1 gap-4', (showMaintenance || showHousekeeping) ? 'lg:grid-cols-3' : 'lg:grid-cols-2')}>
        {/* Occupancy */}
        <div className={cardClass}>
          <SectionHeader title={t('Room Occupancy')} sub={t('Live occupancy rate')} />
          <div className="flex items-center justify-between mb-3">
            <span className="text-4xl font-bold text-slate-900 tabular-nums">{occ}%</span>
            <div className={clsx('w-16 h-16 rounded-full flex items-center justify-center border-4',
              occ >= 80 ? 'border-emerald-400 bg-emerald-50' : occ >= 50 ? 'border-blue-400 bg-blue-50' : 'border-amber-400 bg-amber-50')}>
              <HomeIcon className={clsx('w-7 h-7', occ >= 80 ? 'text-emerald-500' : occ >= 50 ? 'text-blue-500' : 'text-amber-500')} />
            </div>
          </div>
          <div className="w-full h-3 bg-slate-100 rounded-full overflow-hidden mb-4">
            <div className={clsx('h-full rounded-full transition-all duration-1000',
              occ >= 80 ? 'bg-gradient-to-r from-emerald-400 to-emerald-500' :
              occ >= 50 ? 'bg-gradient-to-r from-blue-400 to-blue-500' :
              'bg-gradient-to-r from-amber-400 to-orange-400')}
              style={{ width: `${Math.min(occ, 100)}%` }} />
          </div>
          <div className="grid grid-cols-3 gap-2">
            {[
              { label: t('Occupied'),  value: stats?.occupied_rooms  ?? 0, color: 'text-blue-600',    bg: 'bg-blue-50' },
              { label: t('Available'), value: stats?.available_rooms ?? 0, color: 'text-emerald-600', bg: 'bg-emerald-50' },
              { label: t('Total'),     value: stats?.total_rooms     ?? 0, color: 'text-slate-700',   bg: 'bg-slate-50' },
            ].map((item) => (
              <div key={item.label} className={clsx('text-center p-2.5 rounded-xl', item.bg)}>
                <p className={clsx('text-xl font-bold', item.color)}>{item.value}</p>
                <p className="text-[11px] text-slate-500 mt-0.5">{item.label}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Today's activity */}
        <div className={cardClass}>
          <SectionHeader title={t('Today\'s Activity')} sub={t('Real-time movement overview')} />
          <div className="space-y-4">
            {[
              { label: t('Check-ins'),    value: stats?.check_ins_today          ?? 0, color: 'bg-gradient-to-r from-emerald-400 to-emerald-500', text: 'text-emerald-600' },
              { label: t('Check-outs'),   value: stats?.check_outs_today         ?? 0, color: 'bg-gradient-to-r from-amber-400 to-orange-400',    text: 'text-amber-600' },
              { label: t('Reservations'), value: stats?.total_reservations_today ?? 0, color: 'bg-gradient-to-r from-blue-400 to-blue-500',       text: 'text-blue-600' },
            ].map((item) => {
              const max = Math.max(stats?.total_rooms ?? 1, item.value, 1);
              const pct = Math.min(100, (item.value / max) * 100);
              return (
                <div key={item.label}>
                  <div className="flex items-center justify-between text-sm mb-2">
                    <span className="text-slate-600 font-medium">{item.label}</span>
                    <span className={clsx('font-bold tabular-nums', item.text)}>{item.value}</span>
                  </div>
                  <div className="w-full h-2.5 bg-slate-100 rounded-full overflow-hidden">
                    <div className={clsx('h-full rounded-full transition-all duration-1000', item.color)} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Operations */}
        {(showMaintenance || showHousekeeping) && (
        <div className={cardClass}>
          <SectionHeader title={t('Operations Status')} sub={t('Pending tasks by department')} />
          <div className="space-y-3">
            {showMaintenance && <div className="flex items-center gap-3.5 p-4 rounded-2xl bg-gradient-to-br from-orange-50 to-amber-50 border border-orange-100">
              <div className="w-11 h-11 rounded-xl bg-orange-100 flex items-center justify-center flex-shrink-0">
                <WrenchScrewdriverIcon className="w-5 h-5 text-orange-600" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-bold text-orange-800">{t('Maintenance')}</p>
                <p className="text-xs text-orange-500 mt-0.5">{((stats?.pending_maintenance ?? 0) !== 1 ? t('{count} tasks pending', { count: stats?.pending_maintenance ?? 0 }) : t('{count} task pending', { count: stats?.pending_maintenance ?? 0 }))}</p>
              </div>
              <span className="text-3xl font-black text-orange-600 tabular-nums">{stats?.pending_maintenance ?? 0}</span>
            </div>}
            {showHousekeeping && <div className="flex items-center gap-3.5 p-4 rounded-2xl bg-gradient-to-br from-emerald-50 to-teal-50 border border-emerald-100">
              <div className="w-11 h-11 rounded-xl bg-emerald-100 flex items-center justify-center flex-shrink-0">
                <SparklesIcon className="w-5 h-5 text-emerald-600" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-bold text-emerald-800">{t('Housekeeping')}</p>
                <p className="text-xs text-emerald-500 mt-0.5">{((stats?.housekeeping_pending ?? 0) !== 1 ? t('{count} rooms to clean', { count: stats?.housekeeping_pending ?? 0 }) : t('{count} room to clean', { count: stats?.housekeeping_pending ?? 0 }))}</p>
              </div>
              <span className="text-3xl font-black text-emerald-600 tabular-nums">{stats?.housekeeping_pending ?? 0}</span>
            </div>}
          </div>
        </div>
        )}
      </div>

    </>
  );
}

/* --- HOUSEKEEPING ------------------------------------------ */
function HousekeepingDashboard({ stats }: { stats: DashboardStats | null }) {
  const pending = stats?.housekeeping_pending ?? 0;
  const total = stats?.total_rooms ?? 0;
  const occupied = stats?.occupied_rooms ?? 0;
  const clean = Math.max(0, total - pending - occupied);

  return (
    <>
      <StatGrid cols={3}>
        <StatCard label={t('Rooms to Clean')} value={pending} hint={t('Pending housekeeping')} tone="amber" />
        <StatCard label={t('Clean Rooms')}    value={clean}   hint={t('Ready for guests')}     tone="green" />
        <StatCard label={t('Total Rooms')}    value={total}   hint={t('In this property')}     tone="brand" />
      </StatGrid>

      <div className={`${cardClass} max-w-lg`}>
        <SectionHeader title={t('Cleaning Progress')} sub={t('Today\'s housekeeping overview')} />
        <div className="w-full h-4 bg-slate-100 rounded-full overflow-hidden mb-3">
          <div className="h-full bg-gradient-to-r from-emerald-400 to-teal-500 rounded-full transition-all duration-1000"
            style={{ width: total > 0 ? `${Math.min(100, (clean / total) * 100)}%` : '0%' }} />
        </div>
        <div className="flex justify-between text-xs text-slate-500 mb-5">
          <span>{t('{clean} cleaned', { clean })}</span>
          <span>{t('{pending} pending', { pending })}</span>
        </div>
      </div>
    </>
  );
}

/* --- MAINTENANCE ------------------------------------------- */
function MaintenanceDashboard() {
  const [mStats, setMStats] = useState<{
    pending_requests: number;
    assigned_requests: number;
    in_progress_requests: number;
    completed_today: number;
    emergency_requests: number;
    overdue_requests: number;
    pool_requests: number;
    total_assets: number;
    assets_due_maintenance: number;
    assets_under_warranty: number;
    avg_resolution_hours: number;
  } | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get('/api/v1/maintenance/dashboard/')
      .then((r) => setMStats(r.data))
      .catch((err) => setError(apiErrorMessage(err, t('Could not load the maintenance figures.'))));
  }, []);

  return (
    <>
      <StatGrid>
        <StatCard label={t('In Pool')}        value={mStats?.pool_requests        ?? '…'} hint={t('Unclaimed — grab one')} tone="violet" />
        <StatCard label={t('Assigned to Me')} value={mStats?.assigned_requests    ?? '…'} hint={t('Waiting to start')}     tone="brand" />
        <StatCard label={t('In Progress')}    value={mStats?.in_progress_requests ?? '…'} hint={t('Currently working')}    tone="amber" />
        <StatCard label={t('Done Today')}     value={mStats?.completed_today      ?? '…'} hint={t('Completed tasks')}      tone="green" />
      </StatGrid>
      {error && <p className="text-sm text-red-600">{error}</p>}
    </>
  );
}

/* --- GUEST ------------------------------------------------- */
function NoAccessDashboard() {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-4">
      <div className="w-20 h-20 rounded-3xl bg-blue-50 flex items-center justify-center">
        <HomeIcon className="w-10 h-10 text-blue-500" />
      </div>
      <h2 className="text-2xl font-bold text-slate-800">{t('Welcome')}</h2>
      <p className="text-slate-500 text-sm max-w-sm text-center">
        {t('Your account has no permissions at this property yet. Ask your manager or the hotel owner to give your role what you need for your work.')}
      </p>
    </div>
  );
}

/* --- SUPERADMIN Dashboard ---------------------------------- */
interface PropertyItem {
  id: number;
  name: string;
  code: string;
  property_type: string;
  city: string;
  country: string;
  star_rating: number;
  total_rooms: number;
  is_active: boolean;
}

function SuperAdminDashboard() {
  const { setActingProperty } = useAuth();
  const [properties, setProperties] = useState<PropertyItem[]>([]);
  const [userCount, setUserCount] = useState<number | null>(null);
  const [propLoading, setPropLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get<PropertyItem[]>('/api/v1/properties/', { headers: { 'X-Property-Id': '' } })
      .then((r) => setProperties(Array.isArray(r.data) ? r.data : (r.data as any).results ?? []))
      .catch((err) => setError(apiErrorMessage(err, t('Could not load the properties.'))))
      .finally(() => setPropLoading(false));

    api.get('/api/v1/auth/users/', { headers: { 'X-Property-Id': '' } })
      .then((r: any) => {
        const data = r.data;
        setUserCount(Array.isArray(data) ? data.length : (data.count ?? data.results?.length ?? null));
      })
      .catch(() => {});
  }, []);

  const typeColors: Record<string, string> = {
    HOTEL: 'bg-blue-100 text-blue-700',
    RESORT: 'bg-emerald-100 text-emerald-700',
    MOTEL: 'bg-amber-100 text-amber-700',
    HOSTEL: 'bg-violet-100 text-violet-700',
    APARTMENT: 'bg-pink-100 text-pink-700',
    VILLA: 'bg-teal-100 text-teal-700',
    GUESTHOUSE: 'bg-orange-100 text-orange-700',
  };

  return (
    <>
      {/* System stats row */}
      <StatGrid cols={3}>
        <StatCard
          label={t('Total Properties')}
          value={propLoading ? '…' : properties.length}
          hint={t('Registered in system')}
          tone="amber"
        />
        <StatCard
          label={t('Active Properties')}
          value={propLoading ? '…' : properties.filter((p) => p.is_active).length}
          hint={t('Currently operating')}
          tone="green"
        />
        <StatCard
          label={t('System Users')}
          value={userCount ?? '…'}
          hint={t('Across all properties')}
          tone="violet"
        />
      </StatGrid>

      {/* Quick actions for system admin */}
      <div className={cardClass}>
        <SectionHeader title={t('System Actions')} sub={t('Manage all properties and users')} />
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <QuickAction label={t('Manage Properties')}   href="/property"   icon={GlobeAltIcon}    bg="bg-amber-50 border-amber-100"   iconColor="bg-amber-500" />
          <QuickAction label={t('Manage All Users')}    href="/users"      icon={UsersIcon}       bg="bg-violet-50 border-violet-100" iconColor="bg-violet-500" />
          <QuickAction label={t('Audit Logs')}          href="/audit-logs" icon={ClipboardDocumentListIcon} bg="bg-slate-50 border-slate-200" iconColor="bg-slate-600" />
          <QuickAction label={t('Modules per Property')} href="/modules"  icon={WrenchScrewdriverIcon} bg="bg-red-50 border-red-100" iconColor="bg-red-500" />
        </div>
      </div>

      {/* Properties list */}
      <div className={cardClass}>
        <SectionHeader title={t('All Properties')} sub={t('Choose a property to work on it (its rooms, reservations, staff, roles ...)')} />
        {error && <p className="mb-3 text-sm text-red-600">{error}</p>}
        {propLoading ? (
          <LoadingState />
        ) : properties.length === 0 ? (
          <EmptyState icon={BuildingOfficeIcon} title={t('No properties found.')} />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {properties.map((prop) => (
              <button
                type="button"
                key={prop.id}
                onClick={() => setActingProperty({ id: prop.id, name: prop.name })}
                className="text-left flex items-start gap-3 p-4 rounded-xl border border-slate-100 hover:border-brand-200 hover:bg-brand-50/40 transition-all group"
              >
                <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                  <BuildingOfficeIcon className="w-5 h-5 text-brand-600" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <p className="font-semibold text-slate-800 text-sm truncate">{prop.name}</p>
                    <span className={clsx('text-[10px] font-bold px-2 py-0.5 rounded-full', typeColors[prop.property_type] ?? 'bg-slate-100 text-slate-600')}>
                      {prop.property_type}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-0.5 truncate">{prop.city}, {prop.country}</p>
                  <div className="flex items-center gap-3 mt-1.5">
                    <span className="text-xs text-slate-500">{t('{total_rooms} rooms', { total_rooms: prop.total_rooms })}</span>
                    <span className={clsx('text-[10px] font-semibold px-1.5 py-0.5 rounded-full', prop.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600')}>
                      {prop.is_active ? t('Active') : t('Inactive')}
                    </span>
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </>
  );
}


/* --- Quick actions (each shown when the user may open its page) --- */
const QUICK_ACTIONS: QuickActionProps[] = [
  { label: msg('New Reservation'), href: '/reservations/new', icon: CalendarDaysIcon,          iconColor: 'bg-blue-500' },
  { label: msg('Check In'),        href: '/checkin',          icon: ArrowRightOnRectangleIcon, iconColor: 'bg-emerald-500' },
  { label: msg('Check Out'),       href: '/checkout',         icon: ArrowLeftOnRectangleIcon,  iconColor: 'bg-amber-500' },
  { label: msg('Guests'),          href: '/guests',           icon: UsersIcon,                 iconColor: 'bg-teal-500' },
  { label: msg('Rooms'),           href: '/rooms',            icon: BuildingOfficeIcon,        iconColor: 'bg-sky-500' },
  { label: msg('Housekeeping'),    href: '/housekeeping',     icon: SparklesIcon,              iconColor: 'bg-emerald-600' },
  { label: msg('Maintenance'),     href: '/maintenance',      icon: WrenchScrewdriverIcon,     iconColor: 'bg-orange-500' },
  { label: msg('POS'),             href: '/pos',              icon: ShoppingCartIcon,          iconColor: 'bg-pink-500' },
  { label: msg('Billing'),         href: '/billing',          icon: BanknotesIcon,             iconColor: 'bg-emerald-500' },
  { label: msg('Reports'),         href: '/reports',          icon: ChartBarIcon,              iconColor: 'bg-violet-500' },
  { label: msg('Night Audit'),     href: '/night-audit',      icon: MoonIcon,                  iconColor: 'bg-slate-700' },
  { label: msg('Users'),           href: '/users',            icon: UsersIcon,                 iconColor: 'bg-indigo-500' },
];

interface FinanceStats {
  total_rooms?: number;
  occupied?: number;
  rooms_sold?: number;
  occupancy_percent?: number;
  arrivals?: number;
  departures?: number;
  revenue?: number;
  total_revenue?: number;
  money_received?: number;
  received_with_restaurant?: boolean;
}

/* --- Main Dashboard Page ----------------------------------- */
/**
 * Widgets are chosen from permissions only (never from the role name), and
 * each widget calls only the endpoint its permission opens.
 */
export default function DashboardPage() {
  const { user, permissions, can, isSystemAdmin, actingProperty } = useAuth();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [hkStats, setHkStats] = useState<DashboardStats | null>(null);
  const [finance, setFinance] = useState<FinanceStats | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const systemOverview = isSystemAdmin && !actingProperty;
  const showFrontOffice = !systemOverview && can('frontdesk.view');
  const showHousekeeping = !systemOverview && !showFrontOffice && can('housekeeping.view');
  const showMaintenance = !systemOverview && !showFrontOffice && can('maintenance.view');
  const showFinance = !systemOverview && !showFrontOffice && can('reports.view');

  useEffect(() => {
    if (!user) return;
    const calls: Promise<unknown>[] = [];
    const fail = (err: any) => setError(apiErrorMessage(err, t('Could not load the dashboard figures.')));
    if (showFrontOffice) {
      calls.push(api.get<DashboardStats>('/api/v1/frontdesk/dashboard-stats/').then((r) => setStats(r.data)).catch(fail));
    }
    if (showHousekeeping) {
      calls.push(api.get<any>('/api/v1/housekeeping/dashboard/').then((r) => {
        const d = r.data;
        const cleanRooms = d.clean_rooms ?? 0;
        const pendingTasks = d.pending_tasks ?? 0;
        const totalRooms = d.total_rooms
          ?? (cleanRooms + (d.dirty_rooms ?? 0) + (d.inspecting_rooms ?? 0) + (d.out_of_order_rooms ?? 0));
        setHkStats({
          total_rooms: totalRooms,
          occupied_rooms: Math.max(0, totalRooms - cleanRooms - pendingTasks),
          available_rooms: cleanRooms,
          occupancy_rate: 0,
          total_reservations_today: 0,
          check_ins_today: 0,
          check_outs_today: 0,
          revenue_today: 0,
          pending_maintenance: 0,
          housekeeping_pending: pendingTasks,
        });
      }).catch(fail));
    }
    if (showFinance) {
      calls.push(api.get<FinanceStats>('/api/v1/reports/dashboard/').then((r) => setFinance(r.data)).catch(fail));
    }
    Promise.all(calls).finally(() => setLoading(false));
  }, [user, showFrontOffice, showHousekeeping, showFinance]);

  const today = hotelTime().toLocaleDateString(dateLocale(), {
    weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
  });

  const quickActions = systemOverview ? [] : QUICK_ACTIONS.filter((a) => isRouteAllowed(a.href, user, permissions));
  const roleLabel = isSystemAdmin
    ? t('System Admin')
    : t(user?.custom_role?.name ?? (user?.role === 'ADMIN' ? msg('Owner (Admin)') : (user?.role ?? '').replace(/_/g, ' ')));
  const nothing = !systemOverview && !showFrontOffice && !showHousekeeping && !showMaintenance && !showFinance
    && quickActions.length === 0;

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <PageHeader
          icon={HomeIcon}
          title={t('Dashboard')}
          subtitle={<>
            <span className="font-semibold text-slate-700">{getGreeting()}, {user?.first_name}!</span>
            <span className="ml-2">{today}</span>
            {actingProperty?.name && (
              <span className="ml-2 text-slate-400 font-medium">· {actingProperty.name}</span>
            )}
            {systemOverview && (
              <span className="ml-2 text-amber-600 font-medium">· {t('System Administrator')}</span>
            )}
          </>}
          actions={<>
            <span className="text-xs font-bold px-3 py-1.5 rounded-full bg-brand-100 text-brand-700">
              {roleLabel}
            </span>
            {!systemOverview && isRouteAllowed('/reservations/new', user, permissions) && (
              <Link href="/reservations/new" className={btnPrimary}>
                <PlusIcon className="w-4 h-4" />
                {t('New Reservation')}
              </Link>
            )}
          </>}
        />

        {error && <p className="text-sm text-red-600">{error}</p>}

        {systemOverview && <SuperAdminDashboard />}

        {!systemOverview && loading && (showFrontOffice || showHousekeeping || showFinance) && <LoadingState />}

        {showFrontOffice && !loading && (
          <FrontOfficeOverview
            stats={stats}
            showRevenue={can('reports.financial')}
            showMaintenance={can('maintenance.view')}
            showHousekeeping={can('housekeeping.view')}
          />
        )}

        {showHousekeeping && !loading && <HousekeepingDashboard stats={hkStats} />}

        {showMaintenance && <MaintenanceDashboard />}

        {showFinance && !loading && finance && (
          <StatGrid>
            {can('reports.financial') && (
              <StatCard label={t('Revenue Today')} value={formatMoney(finance.revenue ?? finance.total_revenue ?? 0)} hint={receivedHint(formatMoney(finance.money_received ?? 0), finance)} tone="green" />
            )}
            <StatCard label={t('Occupancy')} value={`${finance.occupancy_percent ?? 0}%`} hint={t('{occupied} of {total_rooms} rooms', { occupied: finance.occupied ?? finance.rooms_sold ?? 0, total_rooms: finance.total_rooms ?? 0 })} tone="violet" />
            <StatCard label={t('Arrivals')}    value={finance.arrivals ?? 0}   hint={t('Expected today')} tone="brand" />
            <StatCard label={t('Departures')}  value={finance.departures ?? 0} hint={t('Expected today')} tone="amber" />
          </StatGrid>
        )}

        {quickActions.length > 0 && (
          <div className={cardClass}>
            <SectionHeader title={t('Quick Actions')} />
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              {quickActions.map((a) => <QuickAction key={a.label} {...a} label={t(a.label)} />)}
            </div>
          </div>
        )}

        {nothing && <NoAccessDashboard />}

      </div>
    </Layout>
  );
}
