'use client';

import { useEffect, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import { useRouter } from 'next/navigation';
import api from '@/lib/api';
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

interface DashboardStats {
  total_rooms: number;
  occupied_rooms: number;
  available_rooms: number;
  occupancy_rate: number;
  total_reservations_today: number;
  check_ins_today: number;
  check_outs_today: number;
  revenue_today: number;
  pending_maintenance: number;
  housekeeping_pending: number;
}

function getGreeting() {
  const h = new Date().getHours();
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  if (h < 21) return 'Good evening';
  return 'Good night';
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

/* --- ADMIN / MANAGER --------------------------------------- */
function AdminManagerDashboard({ stats }: { stats: DashboardStats | null }) {
  const occ = stats?.occupancy_rate ?? 0;
  return (
    <>
      <StatGrid>
        <StatCard label="Occupied Rooms"   value={`${stats?.occupied_rooms ?? 0} / ${stats?.total_rooms ?? 0}`} hint={`${stats?.available_rooms ?? 0} available`} tone="brand" />
        <StatCard label="Check-ins Today"  value={stats?.check_ins_today ?? 0}          hint={`${stats?.total_reservations_today ?? 0} total reservations`} tone="green" />
        <StatCard label="Check-outs Today" value={stats?.check_outs_today ?? 0}         hint="Scheduled departures" tone="amber" />
        <StatCard label="Revenue Today"    value={`$${(stats?.revenue_today ?? 0).toLocaleString()}`} hint="Today's earnings" tone="violet" />
      </StatGrid>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Occupancy */}
        <div className={cardClass}>
          <SectionHeader title="Room Occupancy" sub="Live occupancy rate" />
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
              { label: 'Occupied',  value: stats?.occupied_rooms  ?? 0, color: 'text-blue-600',    bg: 'bg-blue-50' },
              { label: 'Available', value: stats?.available_rooms ?? 0, color: 'text-emerald-600', bg: 'bg-emerald-50' },
              { label: 'Total',     value: stats?.total_rooms     ?? 0, color: 'text-slate-700',   bg: 'bg-slate-50' },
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
          <SectionHeader title="Today's Activity" sub="Real-time movement overview" />
          <div className="space-y-4">
            {[
              { label: 'Check-ins',    value: stats?.check_ins_today          ?? 0, color: 'bg-gradient-to-r from-emerald-400 to-emerald-500', text: 'text-emerald-600' },
              { label: 'Check-outs',   value: stats?.check_outs_today         ?? 0, color: 'bg-gradient-to-r from-amber-400 to-orange-400',    text: 'text-amber-600' },
              { label: 'Reservations', value: stats?.total_reservations_today ?? 0, color: 'bg-gradient-to-r from-blue-400 to-blue-500',       text: 'text-blue-600' },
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
        <div className={cardClass}>
          <SectionHeader title="Operations Status" sub="Pending tasks by department" />
          <div className="space-y-3">
            <div className="flex items-center gap-3.5 p-4 rounded-2xl bg-gradient-to-br from-orange-50 to-amber-50 border border-orange-100">
              <div className="w-11 h-11 rounded-xl bg-orange-100 flex items-center justify-center flex-shrink-0">
                <WrenchScrewdriverIcon className="w-5 h-5 text-orange-600" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-bold text-orange-800">Maintenance</p>
                <p className="text-xs text-orange-500 mt-0.5">{stats?.pending_maintenance ?? 0} task{(stats?.pending_maintenance ?? 0) !== 1 ? 's' : ''} pending</p>
              </div>
              <span className="text-3xl font-black text-orange-600 tabular-nums">{stats?.pending_maintenance ?? 0}</span>
            </div>
            <div className="flex items-center gap-3.5 p-4 rounded-2xl bg-gradient-to-br from-emerald-50 to-teal-50 border border-emerald-100">
              <div className="w-11 h-11 rounded-xl bg-emerald-100 flex items-center justify-center flex-shrink-0">
                <SparklesIcon className="w-5 h-5 text-emerald-600" />
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-bold text-emerald-800">Housekeeping</p>
                <p className="text-xs text-emerald-500 mt-0.5">{stats?.housekeeping_pending ?? 0} room{(stats?.housekeeping_pending ?? 0) !== 1 ? 's' : ''} to clean</p>
              </div>
              <span className="text-3xl font-black text-emerald-600 tabular-nums">{stats?.housekeeping_pending ?? 0}</span>
            </div>
          </div>
        </div>
      </div>

      <div className={cardClass}>
        <SectionHeader title="Quick Actions" />
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            { label: 'New Reservation', href: '/reservations/new', icon: CalendarDaysIcon,         bg: 'bg-blue-50 hover:bg-blue-100 border-blue-100',       iconColor: 'bg-blue-500' },
            { label: 'Check In',        href: '/checkin',          icon: ArrowRightOnRectangleIcon, bg: 'bg-emerald-50 hover:bg-emerald-100 border-emerald-100', iconColor: 'bg-emerald-500' },
            { label: 'Check Out',       href: '/checkin',          icon: ArrowLeftOnRectangleIcon,  bg: 'bg-amber-50 hover:bg-amber-100 border-amber-100',     iconColor: 'bg-amber-500' },
            { label: 'Guests',          href: '/guests',           icon: UsersIcon,                 bg: 'bg-teal-50 hover:bg-teal-100 border-teal-100',        iconColor: 'bg-teal-500' },
            { label: 'Reports',         href: '/reports',          icon: ChartBarIcon,              bg: 'bg-violet-50 hover:bg-violet-100 border-violet-100',  iconColor: 'bg-violet-500' },
            { label: 'Night Audit',     href: '/night-audit',      icon: MoonIcon,                  bg: 'bg-slate-50 hover:bg-slate-100 border-slate-200',     iconColor: 'bg-slate-700' },
          ].map((a) => <QuickAction key={a.label} {...a} />)}
        </div>
      </div>
    </>
  );
}

/* --- FRONT DESK -------------------------------------------- */
function FrontDeskDashboard({ stats }: { stats: DashboardStats | null }) {
  return (
    <>
      <StatGrid>
        <StatCard label="Available Rooms"  value={stats?.available_rooms ?? 0}          hint={`${stats?.total_rooms ?? 0} total rooms`} tone="brand" />
        <StatCard label="Check-ins Today"  value={stats?.check_ins_today ?? 0}          hint="Arrivals expected"                        tone="green" />
        <StatCard label="Check-outs Today" value={stats?.check_outs_today ?? 0}         hint="Departures scheduled"                     tone="amber" />
        <StatCard label="Reservations"     value={stats?.total_reservations_today ?? 0} hint="Today's bookings"                         tone="violet" />
      </StatGrid>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className={cardClass}>
          <SectionHeader title="Room Availability" sub="Current snapshot" />
          <div className="space-y-3">
            {[
              { label: 'Occupied',  value: stats?.occupied_rooms  ?? 0, total: stats?.total_rooms ?? 1, bar: 'bg-gradient-to-r from-blue-400 to-blue-500',     badge: 'bg-blue-50 text-blue-700' },
              { label: 'Available', value: stats?.available_rooms ?? 0, total: stats?.total_rooms ?? 1, bar: 'bg-gradient-to-r from-emerald-400 to-emerald-500', badge: 'bg-emerald-50 text-emerald-700' },
            ].map((item) => (
              <div key={item.label}>
                <div className="flex justify-between text-sm mb-1.5">
                  <span className="text-slate-600 font-medium">{item.label}</span>
                  <span className={clsx('font-bold px-2 rounded-full text-xs py-0.5', item.badge)}>{item.value}</span>
                </div>
                <div className="h-2.5 bg-slate-100 rounded-full overflow-hidden">
                  <div className={clsx('h-full rounded-full transition-all duration-1000', item.bar)}
                    style={{ width: `${Math.min(100, (item.value / item.total) * 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>
        <div className={cardClass}>
          <SectionHeader title="Quick Actions" />
          <div className="grid grid-cols-2 gap-3">
            {[
              { label: 'New Reservation', href: '/reservations/new', icon: CalendarDaysIcon,         bg: 'bg-blue-50 hover:bg-blue-100 border-blue-100',       iconColor: 'bg-blue-500' },
              { label: 'Check In',        href: '/checkin',          icon: ArrowRightOnRectangleIcon, bg: 'bg-emerald-50 hover:bg-emerald-100 border-emerald-100', iconColor: 'bg-emerald-500' },
              { label: 'Check Out',       href: '/checkin',          icon: ArrowLeftOnRectangleIcon,  bg: 'bg-amber-50 hover:bg-amber-100 border-amber-100',     iconColor: 'bg-amber-500' },
              { label: 'Guest List',      href: '/guests',           icon: UsersIcon,                 bg: 'bg-teal-50 hover:bg-teal-100 border-teal-100',        iconColor: 'bg-teal-500' },
            ].map((a) => <QuickAction key={a.label} {...a} />)}
          </div>
        </div>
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
        <StatCard label="Rooms to Clean" value={pending} hint="Pending housekeeping" tone="amber" />
        <StatCard label="Clean Rooms"    value={clean}   hint="Ready for guests"     tone="green" />
        <StatCard label="Total Rooms"    value={total}   hint="In this property"     tone="brand" />
      </StatGrid>

      <div className={`${cardClass} max-w-lg`}>
        <SectionHeader title="Cleaning Progress" sub="Today's housekeeping overview" />
        <div className="w-full h-4 bg-slate-100 rounded-full overflow-hidden mb-3">
          <div className="h-full bg-gradient-to-r from-emerald-400 to-teal-500 rounded-full transition-all duration-1000"
            style={{ width: total > 0 ? `${Math.min(100, (clean / total) * 100)}%` : '0%' }} />
        </div>
        <div className="flex justify-between text-xs text-slate-500 mb-5">
          <span>{clean} cleaned</span>
          <span>{pending} pending</span>
        </div>
        <QuickAction label="View Room Status" href="/housekeeping" icon={ClipboardDocumentListIcon} bg="bg-emerald-50 hover:bg-emerald-100 border-emerald-100" iconColor="bg-emerald-500" />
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

  useEffect(() => {
    api.get('/api/v1/maintenance/dashboard/')
      .then((r) => setMStats(r.data))
      .catch(() => {});
  }, []);

  return (
    <>
      <StatGrid>
        <StatCard label="In Pool"        value={mStats?.pool_requests        ?? '…'} hint="Unclaimed — grab one" tone="violet" />
        <StatCard label="Assigned to Me" value={mStats?.assigned_requests    ?? '…'} hint="Waiting to start"     tone="brand" />
        <StatCard label="In Progress"    value={mStats?.in_progress_requests ?? '…'} hint="Currently working"    tone="amber" />
        <StatCard label="Done Today"     value={mStats?.completed_today      ?? '…'} hint="Completed tasks"      tone="green" />
      </StatGrid>
      <div className={`${cardClass} max-w-sm`}>
        <SectionHeader title="Quick Actions" />
        <div className="grid grid-cols-1 gap-3">
          <QuickAction label="My Tasks" href="/maintenance" icon={WrenchScrewdriverIcon} bg="bg-orange-50 hover:bg-orange-100 border-orange-100" iconColor="bg-orange-500" />
        </div>
      </div>
    </>
  );
}

/* --- ACCOUNTANT -------------------------------------------- */
function AccountantDashboard({ stats }: { stats: DashboardStats | null }) {
  return (
    <>
      <StatGrid>
        <StatCard label="Revenue Today"      value={`$${(stats?.revenue_today ?? 0).toLocaleString()}`} hint="Today's earnings"                  tone="green" />
        <StatCard label="Total Reservations" value={stats?.total_reservations_today ?? 0}               hint="Active today"                      tone="brand" />
        <StatCard label="Occupied Rooms"     value={stats?.occupied_rooms ?? 0}                         hint={`of ${stats?.total_rooms ?? 0} total`} tone="violet" />
        <StatCard label="Occupancy Rate"     value={`${stats?.occupancy_rate ?? 0}%`}                   hint="Current rate"                      tone="amber" />
      </StatGrid>
      <div className={cardClass}>
        <SectionHeader title="Finance Quick Actions" />
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 max-w-md">
          {[
            { label: 'Billing',     href: '/billing',     icon: BanknotesIcon,  bg: 'bg-emerald-50 hover:bg-emerald-100 border-emerald-100', iconColor: 'bg-emerald-500' },
            { label: 'Reports',     href: '/reports',     icon: ChartBarIcon,   bg: 'bg-violet-50 hover:bg-violet-100 border-violet-100',   iconColor: 'bg-violet-500' },
            { label: 'Night Audit', href: '/night-audit', icon: MoonIcon,       bg: 'bg-slate-50 hover:bg-slate-100 border-slate-200',      iconColor: 'bg-slate-700' },
          ].map((a) => <QuickAction key={a.label} {...a} />)}
        </div>
      </div>
    </>
  );
}

/* --- POS STAFF --------------------------------------------- */
function PosStaffDashboard({ stats }: { stats: DashboardStats | null }) {
  return (
    <>
      <StatGrid cols={2}>
        <StatCard label="Active Guests"  value={stats?.occupied_rooms ?? 0}                          hint="Currently checked in" tone="brand" />
        <StatCard label="Revenue Today"  value={`$${(stats?.revenue_today ?? 0).toLocaleString()}`} hint="Today's sales"        tone="green" />
      </StatGrid>
      <div className={`${cardClass} max-w-sm`}>
        <SectionHeader title="Quick Actions" />
        <div className="grid grid-cols-2 gap-3">
          <QuickAction label="POS"        href="/pos"    icon={ShoppingCartIcon} bg="bg-blue-50 hover:bg-blue-100 border-blue-100"   iconColor="bg-blue-500" />
          <QuickAction label="Guest List" href="/guests" icon={UsersIcon}        bg="bg-teal-50 hover:bg-teal-100 border-teal-100"   iconColor="bg-teal-500" />
        </div>
      </div>
    </>
  );
}

/* --- GUEST ------------------------------------------------- */
function GuestDashboard() {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-4">
      <div className="w-20 h-20 rounded-3xl bg-blue-50 flex items-center justify-center">
        <HomeIcon className="w-10 h-10 text-blue-500" />
      </div>
      <h2 className="text-2xl font-bold text-slate-800">Welcome</h2>
      <p className="text-slate-500 text-sm max-w-xs text-center">
        Use the menu to access your reservation details and hotel services.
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
  const [properties, setProperties] = useState<PropertyItem[]>([]);
  const [userCount, setUserCount] = useState<number | null>(null);
  const [propLoading, setPropLoading] = useState(true);

  useEffect(() => {
    api.get<PropertyItem[]>('/api/v1/properties/')
      .then((r) => setProperties(Array.isArray(r.data) ? r.data : (r.data as any).results ?? []))
      .catch(() => {})
      .finally(() => setPropLoading(false));

    api.get('/api/v1/auth/users/')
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
          label="Total Properties"
          value={propLoading ? '…' : properties.length}
          hint="Registered in system"
          tone="amber"
        />
        <StatCard
          label="Active Properties"
          value={propLoading ? '…' : properties.filter((p) => p.is_active).length}
          hint="Currently operating"
          tone="green"
        />
        <StatCard
          label="System Users"
          value={userCount ?? '…'}
          hint="Across all properties"
          tone="violet"
        />
      </StatGrid>

      {/* Quick actions for system admin */}
      <div className={cardClass}>
        <SectionHeader title="System Actions" sub="Manage all properties and users" />
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <QuickAction label="Manage Properties"   href="/property"   icon={GlobeAltIcon}    bg="bg-amber-50 border-amber-100"   iconColor="bg-amber-500" />
          <QuickAction label="Manage All Users"    href="/users"      icon={UsersIcon}       bg="bg-violet-50 border-violet-100" iconColor="bg-violet-500" />
          <QuickAction label="Audit Logs"          href="/audit-logs" icon={ClipboardDocumentListIcon} bg="bg-slate-50 border-slate-200" iconColor="bg-slate-600" />
          <QuickAction label="Django Admin Panel"  href="http://localhost:8000/admin" icon={WrenchScrewdriverIcon} bg="bg-red-50 border-red-100" iconColor="bg-red-500" />
        </div>
      </div>

      {/* Properties list */}
      <div className={cardClass}>
        <SectionHeader title="All Properties" sub="Full system overview" />
        {propLoading ? (
          <LoadingState />
        ) : properties.length === 0 ? (
          <EmptyState icon={BuildingOfficeIcon} title="No properties found." />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {properties.map((prop) => (
              <Link
                key={prop.id}
                href="/property"
                className="flex items-start gap-3 p-4 rounded-xl border border-slate-100 hover:border-brand-200 hover:bg-brand-50/40 transition-all group"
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
                    <span className="text-xs text-slate-500">{prop.total_rooms} rooms</span>
                    <span className={clsx('text-[10px] font-semibold px-1.5 py-0.5 rounded-full', prop.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600')}>
                      {prop.is_active ? 'Active' : 'Inactive'}
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

/* --- Main Dashboard Page ----------------------------------- */
export default function DashboardPage() {
  const { user, loading: authLoading } = useAuth();
  const router = useRouter();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);

  const isSuperAdmin = user?.is_superuser === true;

  useEffect(() => {
    if (!authLoading && !user) router.push('/login');
  }, [user, authLoading, router]);

  useEffect(() => {
    if (user && !isSuperAdmin) {
      const role = user.role ?? '';

      if (role === 'HOUSEKEEPING') {
        // HK users can't access frontdesk stats; use housekeeping dashboard instead
        api.get<any>('/api/v1/housekeeping/dashboard/')
          .then((r) => {
            const d = r.data;
            const totalRooms = d.total_rooms ?? 0;
            const cleanRooms = d.clean_rooms ?? 0;
            const pendingTasks = d.pending_tasks ?? 0;
            // occupied_rooms drives the "clean = total - pending - occupied" formula in HousekeepingDashboard.
            // We want clean to equal cleanRooms, so: occupied = total - cleanRooms - pendingTasks
            const occupied = Math.max(0, totalRooms - cleanRooms - pendingTasks);
            setStats({
              total_rooms: totalRooms,
              occupied_rooms: occupied,
              available_rooms: cleanRooms,
              occupancy_rate: 0,
              total_reservations_today: 0,
              check_ins_today: 0,
              check_outs_today: 0,
              revenue_today: 0,
              pending_maintenance: 0,
              housekeeping_pending: pendingTasks,
            });
          })
          .catch(() => {})
          .finally(() => setLoading(false));
      } else if (role === 'MAINTENANCE') {
        // MAINTENANCE users can't access frontdesk stats; use maintenance dashboard instead
        api.get<any>('/api/v1/maintenance/dashboard/')
          .then((r) => {
            const d = r.data;
            setStats({
              total_rooms: 0,
              occupied_rooms: 0,
              available_rooms: 0,
              occupancy_rate: 0,
              total_reservations_today: 0,
              check_ins_today: 0,
              check_outs_today: 0,
              revenue_today: 0,
              pending_maintenance: d.pending_requests ?? 0,
              housekeeping_pending: 0,
            });
          })
          .catch(() => {})
          .finally(() => setLoading(false));
      } else {
        api.get<DashboardStats>('/api/v1/frontdesk/dashboard-stats/')
          .then((r) => setStats(r.data))
          .catch(() => {})
          .finally(() => setLoading(false));
      }
    } else if (user && isSuperAdmin) {
      setLoading(false);
    }
  }, [user, isSuperAdmin]);

  if (authLoading || loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-brand-500 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="mt-4 text-slate-500 text-sm">Loading dashboard...</p>
        </div>
      </div>
    );
  }

  const today = new Date().toLocaleDateString('en-US', {
    weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
  });

  const role = user?.role ?? '';
  const isAdminOrManager = role === 'ADMIN' || role === 'MANAGER';

  function renderRoleDashboard() {
    if (isSuperAdmin)            return <SuperAdminDashboard />;
    if (isAdminOrManager)        return <AdminManagerDashboard stats={stats} />;
    if (role === 'FRONT_DESK')   return <FrontDeskDashboard stats={stats} />;
    if (role === 'HOUSEKEEPING') return <HousekeepingDashboard stats={stats} />;
    if (role === 'MAINTENANCE')  return <MaintenanceDashboard />;
    if (role === 'ACCOUNTANT')   return <AccountantDashboard stats={stats} />;
    if (role === 'POS_STAFF')    return <PosStaffDashboard stats={stats} />;
    if (role === 'GUEST')        return <GuestDashboard />;
    return <AdminManagerDashboard stats={stats} />;
  }

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* -- Page header -- */}
        <PageHeader
          icon={HomeIcon}
          title="Dashboard"
          subtitle={<>
            <span className="font-semibold text-slate-700">{getGreeting()}, {user?.first_name}!</span>
            <span className="ml-2">{today}</span>
            {!isSuperAdmin && user?.assigned_property?.name && (
              <span className="ml-2 text-slate-400 font-medium">· {user.assigned_property.name}</span>
            )}
            {isSuperAdmin && (
              <span className="ml-2 text-amber-600 font-medium">· System Administrator</span>
            )}
          </>}
          actions={<>
            <span className={clsx(
              'text-xs font-bold px-3 py-1.5 rounded-full',
              isSuperAdmin        ? 'bg-amber-100 text-amber-800' :
              role === 'ADMIN'        ? 'bg-red-100 text-red-700' :
              role === 'MANAGER'      ? 'bg-violet-100 text-violet-700' :
              role === 'FRONT_DESK'   ? 'bg-blue-100 text-blue-700' :
              role === 'HOUSEKEEPING' ? 'bg-emerald-100 text-emerald-700' :
              role === 'MAINTENANCE'  ? 'bg-orange-100 text-orange-700' :
              role === 'ACCOUNTANT'   ? 'bg-amber-100 text-amber-700' :
              role === 'POS_STAFF'    ? 'bg-pink-100 text-pink-700' :
              'bg-slate-100 text-slate-600',
            )}>
              {isSuperAdmin ? 'SUPERADMIN' : role.replace('_', ' ')}
            </span>

            {(isAdminOrManager || role === 'FRONT_DESK') && (
              <Link href="/reservations/new" className={btnPrimary}>
                <PlusIcon className="w-4 h-4" />
                New Reservation
              </Link>
            )}
          </>}
        />

        {/* -- Role-based content -- */}
        {renderRoleDashboard()}

      </div>
    </Layout>
  );
}

