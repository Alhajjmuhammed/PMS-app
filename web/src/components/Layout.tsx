'use client';

import { ReactNode, useState, useEffect } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import NotificationBell from './NotificationBell';
import clsx from 'clsx';
import { isRouteAllowed } from '@/lib/routes';
import { PropertySwitcher } from './PropertyPicker';
import {
  HomeIcon,
  CalendarDaysIcon,
  BuildingOfficeIcon,
  UsersIcon,
  ArrowLeftOnRectangleIcon,
  SparklesIcon,
  WrenchScrewdriverIcon,
  ShoppingCartIcon,
  BuildingStorefrontIcon,
  ReceiptPercentIcon,
  RectangleStackIcon,
  BanknotesIcon,
  CalculatorIcon,
  DocumentTextIcon,
  WalletIcon,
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
  ShieldCheckIcon,
  Squares2X2Icon,
  UserCircleIcon,
  UserPlusIcon,
  GiftIcon,
} from '@heroicons/react/24/outline';
import { hotelTime, showDate } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';
import { roleText } from '@/lib/roleText';
import LoadFailed from './LoadFailed';
import { tNodes } from '@/lib/i18nNodes';

interface LayoutProps {
  children: ReactNode;
  title?: string;
}

type NavItem = {
  name: string;
  href: string;
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
};

type NavGroup = {
  label?: string;
  items: NavItem[];
};

/**
 * The menu. An item is shown when the route map (lib/routes.ts) lets the user
 * open its page - i.e. only from permissions, never from role names.
 */
const NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { name: msg('Dashboard'), href: '/dashboard', icon: HomeIcon },
    ],
  },
  {
    label: msg('Front Office'),
    items: [
      { name: msg('Walk-in'),      href: '/walk-in',      icon: UserPlusIcon },
      { name: msg('Reservations'), href: '/reservations', icon: CalendarDaysIcon },
      { name: msg('Groups'),       href: '/reservations/groups', icon: UserGroupIcon },
      { name: msg('Rooms'),        href: '/rooms',        icon: BuildingOfficeIcon },
      { name: msg('Guests'),       href: '/guests',       icon: UsersIcon },
      { name: msg('Loyalty'),      href: '/guests/loyalty', icon: GiftIcon },
    ],
  },
  {
    label: msg('Operations'),
    items: [
      { name: msg('Housekeeping'), href: '/housekeeping', icon: SparklesIcon },
      { name: msg('Maintenance'),  href: '/maintenance',  icon: WrenchScrewdriverIcon },
      { name: msg('POS'),          href: '/pos',          icon: ShoppingCartIcon },
    ],
  },
  {
    label: msg('Finance'),
    items: [
      { name: msg('Billing'),     href: '/billing',     icon: BanknotesIcon },
      { name: msg('Restaurant charges'), href: '/restaurant-charges', icon: ReceiptPercentIcon },
      { name: msg('Cashier Shifts'), href: '/cashier', icon: CalculatorIcon },
      { name: msg('Payroll'), href: '/payroll', icon: WalletIcon },
      { name: msg('My Payslips'), href: '/my-payslips', icon: DocumentTextIcon },
      { name: msg('Reports'),     href: '/reports',     icon: ChartBarIcon },
      { name: msg('Night Audit'), href: '/night-audit', icon: MoonIcon },
    ],
  },
  {
    label: msg('Management'),
    items: [
      { name: msg('Channels'),              href: '/channels',   icon: SignalIcon },
      { name: msg('Rates'),                 href: '/rates',      icon: TagIcon },
      { name: msg('Users'),                 href: '/users',      icon: UserGroupIcon },
      { name: msg('Roles & Permissions'),   href: '/roles',      icon: ShieldCheckIcon },
      { name: msg('Property'),              href: '/property',   icon: BuildingLibraryIcon },
      { name: msg('Room charges'),          href: '/restaurant', icon: BuildingStorefrontIcon },
      { name: msg('Plan'),                  href: '/plan',       icon: RectangleStackIcon },
      { name: msg('Modules'),               href: '/modules',    icon: Squares2X2Icon },
      { name: msg('Audit Logs'),            href: '/audit-logs', icon: ClipboardDocumentListIcon },
    ],
  },
  {
    items: [
      { name: msg('Settings'), href: '/settings', icon: Cog6ToothIcon },
    ],
  },
];

export default function Layout({ children, title }: LayoutProps) {
  const { user, logout, permissions, isSystemAdmin, actingProperty } = useAuth();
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

  const allItems = NAV_GROUPS.flatMap((g) => g.items);

  const isSuperAdmin = isSystemAdmin;

  const visibleGroups = NAV_GROUPS
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => isRouteAllowed(item.href, user, permissions)),
    }))
    .filter((group) => group.items.length > 0);

  // the longest one: /guests/loyalty has its own line below /guests
  const currentItem = allItems.filter(
    (item) =>
      pathname === item.href ||
      (item.href !== '/dashboard' && pathname.startsWith(item.href + '/')),
  ).sort((a, b) => b.href.length - a.href.length)[0];
  // The pages of the user menu are not in the side bar
  const currentTitle = title || t(currentItem?.name ?? (pathname.startsWith('/profile') ? msg('My Profile')
    : pathname.startsWith('/settings') ? msg('Settings') : pathname.startsWith('/quick-actions') ? msg('Quick Actions') : msg('Dashboard')));

  const userInitials = user
    ? `${user.first_name?.[0] ?? ''}${user.last_name?.[0] ?? ''}`.toUpperCase()
    : '?';
  const roleLabel = isSuperAdmin
    ? t('System Admin')
    : roleText(user);
  const todayLabel = hotelTime().toLocaleDateString(dateLocale('en-GB'), {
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
        <img src="/easyfix-mark.png" alt="Easyfix" className="h-9 w-9 shrink-0" width={85} height={85} />
        {!collapsed && (
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-white">Easyfix <span className="text-accent-400">PMS</span></p>
            <p className="truncate text-xs text-white/60">
              {isSuperAdmin
                ? (actingProperty ? actingProperty.name : t('System Administrator · no property'))
                : (user?.assigned_property?.name ?? t('Property Management'))}
            </p>
          </div>
        )}
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-white/70 hover:bg-white/10 hover:text-white" aria-label={t('Close menu')}>
            <XMarkIcon className="h-5 w-5" />
          </button>
        )}
      </div>

      {/* Navigation */}
      <nav className="relative min-h-0 flex-1 space-y-4 overflow-y-auto overflow-x-hidden px-3 py-4">
        {visibleGroups.map((group, gi) => (
          <div key={gi} className={clsx('space-y-0.5', collapsed && gi > 0 && 'border-t border-white/[0.08] pt-3')}>
            {!collapsed && group.label && <p className="nav-section select-none">{t(group.label)}</p>}
            {group.items.map((item) => {
              const active = item === currentItem;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setSidebarOpen(false)}
                  title={t(item.name)}
                  className={clsx('nav-link select-none', active && 'nav-link-active', collapsed && 'justify-center px-0')}
                >
                  <item.icon />
                  {!collapsed && <span className="truncate">{t(item.name)}</span>}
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
            <p className="text-[11px] font-medium uppercase tracking-wider text-white/55">{t('Signed in as')}</p>
            <p className="truncate text-sm font-semibold text-white">
              {user?.first_name} {user?.last_name}
            </p>
            <p className="truncate text-xs text-accent-300/90">{roleLabel || t('No role')}</p>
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
            aria-label={t('Open menu')}
          >
            <Bars3Icon className="h-5 w-5" />
          </button>
          <button
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
            className="hidden rounded-lg p-2 text-ink-600 hover:bg-ink-100 hover:text-ink-900 md:flex"
            aria-label={t('Toggle menu')}
            title={t('Toggle menu')}
          >
            <Bars3Icon className="h-5 w-5" />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/easyfix-mark.png" alt="" className="h-7 w-7 md:hidden" width={85} height={85} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-[1.0625rem] font-semibold tracking-tight text-ink-900 sm:hidden">{currentTitle}</p>
            <p className="hidden truncate text-sm text-ink-500 lg:block" suppressHydrationWarning>{todayLabel}</p>
            {/* A system admin's hotel switch takes this place on a tablet: half a date helps nobody. */}
            {!isSuperAdmin && <p className="hidden truncate text-sm text-ink-500 sm:max-lg:block" suppressHydrationWarning>{showDate(hotelTime())}</p>}
          </div>

          <PropertySwitcher className="hidden sm:flex" />
          <NotificationBell />

          <div className="relative">
            <button
              type="button"
              onClick={() => setUserMenuOpen(!userMenuOpen)}
              aria-label={t('My account')}
              aria-expanded={userMenuOpen}
              className="flex items-center gap-2.5 rounded-lg px-1.5 py-1.5 transition hover:bg-ink-100 sm:px-2"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-brand-600 to-brand-800 text-xs font-semibold text-white ring-2 ring-accent-400/60">
                {userInitials}
              </span>
              {/* (the hotel chooser of a system administrator needs the room on a tablet) */}
              <span className={clsx('hidden text-left', isSuperAdmin ? 'lg:block' : 'md:block')}>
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
                    <UserCircleIcon className="h-4 w-4 text-ink-400" />{' '}{t('My profile')}
                  </Link>
                  <button
                    onClick={logout}
                    className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-sm text-ink-700 hover:bg-ink-50"
                  >
                    <ArrowLeftOnRectangleIcon className="h-4 w-4 text-ink-400" />{' '}{t('Sign out')}
                  </button>
                </div>
              </>
            )}
          </div>
        </header>

        {/* Page content */}
        <main className="flex-1 overflow-y-auto">
          {isSuperAdmin && (
            <div className="border-b border-brand-100 bg-brand-50/70 px-4 py-2 text-xs text-brand-800 sm:px-6 lg:px-8">
              {actingProperty
                ? tNodes('Working on property {name} as system administrator.', { name: <strong>{actingProperty.name}</strong> })
                : <>{t('No property chosen: hotel pages ask you to choose one.')}</>}
              <PropertySwitcher className="mt-1.5 sm:hidden" />
            </div>
          )}
          <LoadFailed />
          {children}
        </main>
      </div>
    </div>
  );
}
