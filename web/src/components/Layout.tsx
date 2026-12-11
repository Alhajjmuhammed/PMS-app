'use client';

import { ReactNode, useState, useEffect } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import clsx from 'clsx';
import {
  HomeIcon,
  CalendarDaysIcon,
  BuildingOfficeIcon,
  UsersIcon,
  ArrowLeftOnRectangleIcon,
  SparklesIcon,
  WrenchScrewdriverIcon,
  ShoppingCartIcon,
  BanknotesIcon,
  ChartBarIcon,
  MoonIcon,
  SignalIcon,
  TagIcon,
  UserGroupIcon,
  BuildingLibraryIcon,
  ClipboardDocumentListIcon,
  Cog6ToothIcon,
  Bars3Icon,
  XMarkIcon,
  BellIcon,
  UserCircleIcon,
  GlobeAltIcon,
  ServerStackIcon,
} from '@heroicons/react/24/outline';

interface LayoutProps {
  children: ReactNode;
  title?: string;
}

const ALL_ROLES = [
  'ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING',
  'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF', 'GUEST',
];

type NavItem = {
  name: string;
  href: string;
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  roles: string[];
};

type NavGroup = {
  label?: string;
  items: NavItem[];
};

const navGroups: NavGroup[] = [
  {
    items: [
      { name: 'Dashboard', href: '/dashboard', icon: HomeIcon, roles: ALL_ROLES },
    ],
  },
  {
    label: 'Front Office',
    items: [
      { name: 'Reservations', href: '/reservations', icon: CalendarDaysIcon,  roles: ['ADMIN', 'MANAGER', 'FRONT_DESK'] },
      { name: 'Rooms',        href: '/rooms',        icon: BuildingOfficeIcon, roles: ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING'] },
      { name: 'Guests',       href: '/guests',       icon: UsersIcon,          roles: ['ADMIN', 'MANAGER', 'FRONT_DESK'] },
    ],
  },
  {
    label: 'Operations',
    items: [
      { name: 'Housekeeping', href: '/housekeeping', icon: SparklesIcon,          roles: ['ADMIN', 'MANAGER', 'HOUSEKEEPING'] },
      { name: 'Maintenance',  href: '/maintenance',  icon: WrenchScrewdriverIcon, roles: ['ADMIN', 'MANAGER', 'MAINTENANCE'] },
      { name: 'POS',          href: '/pos',          icon: ShoppingCartIcon,      roles: ['ADMIN', 'MANAGER', 'POS_STAFF'] },
    ],
  },
  {
    label: 'Finance',
    items: [
      { name: 'Billing',     href: '/billing',     icon: BanknotesIcon, roles: ['ADMIN', 'MANAGER', 'ACCOUNTANT', 'FRONT_DESK'] },
      // Reports and Night Audit APIs require IsAdminOrManager (403 for ACCOUNTANT)
      { name: 'Reports',     href: '/reports',     icon: ChartBarIcon,  roles: ['ADMIN', 'MANAGER'] },
      { name: 'Night Audit', href: '/night-audit', icon: MoonIcon,      roles: ['ADMIN', 'MANAGER'] },
    ],
  },
  {
    label: 'Management',
    items: [
      { name: 'Channels',   href: '/channels',   icon: SignalIcon,                roles: ['ADMIN', 'MANAGER'] },
      { name: 'Rates',      href: '/rates',      icon: TagIcon,                   roles: ['ADMIN', 'MANAGER'] },
      { name: 'Users',      href: '/users',      icon: UserGroupIcon,             roles: ['ADMIN', 'MANAGER'] },
      { name: 'Property',   href: '/property',   icon: BuildingLibraryIcon,       roles: ['ADMIN'] },
      { name: 'Audit Logs', href: '/audit-logs', icon: ClipboardDocumentListIcon, roles: ['ADMIN'] },
    ],
  },
  {
    items: [
      { name: 'Settings', href: '/settings', icon: Cog6ToothIcon, roles: ALL_ROLES },
    ],
  },
];

export default function Layout({ children, title }: LayoutProps) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    if (typeof window !== 'undefined') {
      return localStorage.getItem('sidebarCollapsed') === 'true';
    }
    return false;
  });

  useEffect(() => {
    localStorage.setItem('sidebarCollapsed', String(sidebarCollapsed));
  }, [sidebarCollapsed]);

  const allItems = navGroups.flatMap((g) => g.items);

  const isSuperAdmin = user?.is_superuser === true;

  // Superadmin gets a dedicated system-level menu — NOT per-hotel menus
  const superAdminNavGroups: NavGroup[] = [
    {
      items: [
        { name: 'Dashboard', href: '/dashboard', icon: HomeIcon, roles: [] },
      ],
    },
    {
      label: 'Properties',
      items: [
        { name: 'All Properties', href: '/property',   icon: GlobeAltIcon,          roles: [] },
        { name: 'System Users',   href: '/users',      icon: UserGroupIcon,         roles: [] },
      ],
    },
    {
      label: 'System',
      items: [
        { name: 'Reports',    href: '/reports',     icon: ChartBarIcon,              roles: [] },
        { name: 'Audit Logs', href: '/audit-logs',  icon: ClipboardDocumentListIcon, roles: [] },
        { name: 'Settings',   href: '/settings',    icon: Cog6ToothIcon,             roles: [] },
      ],
    },
  ];

  const visibleGroups = isSuperAdmin
    ? superAdminNavGroups
    : navGroups
        .map((group) => ({
          ...group,
          items: group.items.filter((item) => user?.role && item.roles.includes(user.role)),
        }))
        .filter((group) => group.items.length > 0);

  const currentItem = allItems.find(
    (item) =>
      pathname === item.href ||
      (item.href !== '/dashboard' && pathname.startsWith(item.href + '/')),
  );
  const isAllowed = isSuperAdmin || !currentItem || !user?.role || currentItem.roles.includes(user.role);
  const currentTitle = title || currentItem?.name || 'Dashboard';

  const userInitials = user
    ? `${user.first_name?.[0] ?? ''}${user.last_name?.[0] ?? ''}`.toUpperCase()
    : '?';
  const roleLabel = isSuperAdmin ? 'Super Admin' : (user?.role?.replace('_', ' ') ?? '');
  const todayLabel = new Date().toLocaleDateString('en-GB', {
    weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
  });

  /* ---- Sidebar JSX (reused by desktop & mobile drawer) ---- */
  const sidebarContent = (collapsed: boolean, onClose?: () => void) => (
    <div className="relative flex flex-col h-full">
      {/* Dot pattern */}
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.06]"
        style={{ backgroundImage: 'radial-gradient(circle at 1px 1px, white 1px, transparent 0)', backgroundSize: '22px 22px' }}
      />

      {/* Brand */}
      <div className={clsx(
        'relative flex h-16 shrink-0 items-center gap-3 border-b border-white/10',
        collapsed ? 'justify-center px-0' : 'px-5',
      )}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/easyfix-mark.png" alt="EasyFix" className="h-9 w-9 shrink-0" width={85} height={85} />
        {!collapsed && (
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-white">EasyFix <span className="text-accent-400">PMS</span></p>
            <p className="truncate text-xs text-white/60">
              {isSuperAdmin ? 'System Administrator' : (user?.assigned_property?.name ?? 'Property Management')}
            </p>
          </div>
        )}
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-white/70 hover:bg-white/10 hover:text-white" aria-label="Close menu">
            <XMarkIcon className="h-5 w-5" />
          </button>
        )}
      </div>

      {/* Navigation */}
      <nav className="relative min-h-0 flex-1 space-y-4 overflow-y-auto overflow-x-hidden px-3 py-4">
        {visibleGroups.map((group, gi) => (
          <div key={gi} className={clsx('space-y-0.5', collapsed && gi > 0 && 'border-t border-white/[0.08] pt-3')}>
            {!collapsed && group.label && <p className="nav-section select-none">{group.label}</p>}
            {group.items.map((item) => {
              const active =
                pathname === item.href ||
                (item.href !== '/dashboard' && pathname.startsWith(item.href + '/'));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setSidebarOpen(false)}
                  title={item.name}
                  className={clsx('nav-link select-none', active && 'nav-link-active', collapsed && 'justify-center px-0')}
                >
                  <item.icon />
                  {!collapsed && <span className="truncate">{item.name}</span>}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Signed in as */}
      {!collapsed && (
        <div className="relative border-t border-white/10 p-3">
          <div className="rounded-xl bg-white/10 px-3 py-2.5">
            <p className="text-[11px] font-medium uppercase tracking-wider text-white/55">Signed in as</p>
            <p className="truncate text-sm font-semibold text-white">
              {user?.first_name} {user?.last_name}
            </p>
            <p className="truncate text-xs text-accent-300/90">{roleLabel || 'No role'}</p>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-ink-50">
      {/* Desktop sidebar */}
      <aside className={clsx(
        'hidden shrink-0 flex-col bg-brand-900 transition-[width] duration-200 ease-in-out md:flex',
        sidebarCollapsed ? 'w-20' : 'w-64',
      )}>
        {sidebarContent(sidebarCollapsed)}
      </aside>

      {/* Mobile overlay + drawer */}
      {sidebarOpen && (
        <>
          <div
            className="fixed inset-0 z-30 bg-ink-950/50 backdrop-blur-sm md:hidden"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-brand-900 shadow-float md:hidden">
            {sidebarContent(false, () => setSidebarOpen(false))}
          </aside>
        </>
      )}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top bar */}
        <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center gap-2 border-b border-ink-200/80 bg-white/90 px-3 backdrop-blur sm:gap-3 sm:px-6 lg:px-8">
          <button
            onClick={() => setSidebarOpen(true)}
            className="rounded-lg p-2 text-ink-600 hover:bg-ink-100 hover:text-ink-900 md:hidden"
            aria-label="Open menu"
          >
            <Bars3Icon className="h-5 w-5" />
          </button>
          <button
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
            className="hidden rounded-lg p-2 text-ink-600 hover:bg-ink-100 hover:text-ink-900 md:flex"
            aria-label="Toggle menu"
            title="Toggle menu"
          >
            <Bars3Icon className="h-5 w-5" />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/easyfix-mark.png" alt="" className="h-7 w-7 md:hidden" width={85} height={85} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-[1.0625rem] font-semibold tracking-tight text-ink-900 sm:hidden">{currentTitle}</p>
            <p className="hidden truncate text-sm text-ink-500 sm:block" suppressHydrationWarning>{todayLabel}</p>
          </div>

          <button className="relative rounded-lg p-2 text-ink-600 hover:bg-ink-100 hover:text-ink-900" aria-label="Notifications" title="Notifications">
            <BellIcon className="h-5 w-5" />
          </button>

          <div className="relative">
            <button
              type="button"
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              className="flex items-center gap-2.5 rounded-lg px-1.5 py-1.5 transition hover:bg-ink-100 sm:px-2"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-brand-600 to-brand-800 text-xs font-semibold text-white ring-2 ring-accent-400/60">
                {userInitials}
              </span>
              <span className="hidden text-left md:block">
                <span className="block max-w-40 truncate text-sm font-medium leading-tight text-ink-900">
                  {user?.first_name} {user?.last_name}
                </span>
                <span className="block max-w-40 truncate text-xs leading-tight text-ink-500">{roleLabel}</span>
              </span>
            </button>
            {userMenuOpen && (
              <>
                <div className="fixed inset-0 z-30" onClick={() => setUserMenuOpen(false)} />
                <div className="absolute right-0 z-40 mt-1.5 w-56 overflow-hidden rounded-xl border border-ink-200 bg-white shadow-float">
                  <div className="border-b border-ink-100 px-4 py-3">
                    <p className="truncate text-sm font-medium text-ink-900">{user?.first_name} {user?.last_name}</p>
                    <p className="truncate text-xs text-ink-500">{user?.email}</p>
                  </div>
                  <Link
                    href="/profile"
                    onClick={() => setUserMenuOpen(false)}
                    className="flex items-center gap-2.5 border-b border-ink-100 px-4 py-2.5 text-sm text-ink-700 hover:bg-ink-50"
                  >
                    <UserCircleIcon className="h-4 w-4 text-ink-400" /> My profile
                  </Link>
                  <button
                    onClick={logout}
                    className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-sm text-ink-700 hover:bg-ink-50"
                  >
                    <ArrowLeftOnRectangleIcon className="h-4 w-4 text-ink-400" /> Sign out
                  </button>
                </div>
              </>
            )}
          </div>
        </header>

        {/* Page content */}
        <main className="flex-1 overflow-y-auto">
          {isAllowed ? (
            children
          ) : (
            <div className="flex flex-col items-center justify-center h-full gap-4 p-8">
              <div className="w-20 h-20 bg-red-50 rounded-3xl flex items-center justify-center">
                <XMarkIcon className="w-10 h-10 text-red-400" />
              </div>
              <div className="text-center">
                <h2 className="text-xl font-bold text-slate-800">Access Denied</h2>
                <p className="text-slate-500 mt-1 text-sm">
                  You don&apos;t have permission to view this page.
                </p>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
