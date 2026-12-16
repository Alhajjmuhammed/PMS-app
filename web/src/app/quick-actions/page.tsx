'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { isRouteAllowed } from '@/lib/routes';
import { useAuth } from '@/contexts/AuthContext';
import {
  BoltIcon, UserPlusIcon, PencilSquareIcon, ArrowRightOnRectangleIcon, ArrowLeftOnRectangleIcon, BanknotesIcon,
  HomeModernIcon, SparklesIcon, WrenchScrewdriverIcon, CreditCardIcon, CalendarDaysIcon,
  ArrowRightStartOnRectangleIcon, ExclamationTriangleIcon, ReceiptPercentIcon, MoonIcon,
  ChartBarIcon, PresentationChartLineIcon, UsersIcon, ArrowUpTrayIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';
import { PageHeader, StatGrid, StatCard } from '@/components/ui';
import { t } from '@/lib/i18n';

type Icon = React.ComponentType<React.SVGProps<SVGSVGElement>>;

interface QuickStat {
  label: string;
  value: number | string;
  color: string;
}

const STAT_TONES: Record<string, 'green' | 'brand' | 'violet' | 'amber'> = {
  green: 'green',
  blue: 'brand',
  purple: 'violet',
  yellow: 'amber',
};

const cardClass = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-5';
const sectionTitle = 'text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3';

function LinkRow({ href, icon: IconCmp, label }: { href: string; icon: Icon; label: string }) {
  return (
    <Link
      href={href}
      className="flex items-center justify-between px-4 py-3 bg-slate-50 hover:bg-slate-100 rounded-xl transition-colors"
    >
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg bg-brand-100 flex items-center justify-center flex-shrink-0">
          <IconCmp className="w-4 h-4 text-brand-600" />
        </div>
        <span className="text-sm text-slate-700 font-semibold">{label}</span>
      </div>
      <ChevronRightIcon className="w-4 h-4 text-slate-400" />
    </Link>
  );
}

export default function QuickActionsPage() {
  const router = useRouter();
  const { user, permissions, can } = useAuth();
  const [stats, setStats] = useState<QuickStat[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  /** Shown only when the user may open the target page (route map). */
  const allowed = (href: string) => isRouteAllowed(href, user, permissions);

  useEffect(() => {
    loadStats();
  }, []);

  const loadStats = async () => {
    try {
      // the page itself needs frontdesk.view, which opens this endpoint
      const response = await api.get('/api/v1/frontdesk/dashboard-stats/');
      setStats([
        { label: t('Check-ins Today'), value: response.data.check_ins_today || 0, color: 'green' },
        { label: t('Check-outs Today'), value: response.data.check_outs_today || 0, color: 'blue' },
        { label: t('Available Rooms'), value: response.data.available_rooms || 0, color: 'purple' },
        { label: t('Pending Tasks'), value: response.data.housekeeping_pending || 0, color: 'yellow' },
      ]);
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to load the figures.')));
    } finally {
      setLoading(false);
    }
  };

  const allActions: { title: string; description: string; icon: Icon; href: string; extra?: boolean }[] = [
    { title: t('Walk-in guest'), description: t('A guest without a booking: straight into a room'), icon: UserPlusIcon, href: '/walk-in' },
    { title: t('New Reservation'), description: t('Create a new room reservation'), icon: PencilSquareIcon, href: '/reservations/new' },
    { title: t('Check In Guest'), description: t('Process guest check-in'), icon: ArrowRightOnRectangleIcon, href: '/checkin' },
    { title: t('Check Out Guest'), description: t('Process guest check-out'), icon: ArrowLeftOnRectangleIcon, href: '/checkout' },
    { title: t('Create Folio'), description: t('Open a new billing folio'), icon: BanknotesIcon, href: '/billing/new' },
    { title: t('Room Status'), description: t('View all room statuses'), icon: HomeModernIcon, href: '/rooms' },
    { title: t('Housekeeping Task'), description: t('Create housekeeping task'), icon: SparklesIcon, href: '/housekeeping/new' },
    { title: t('Maintenance Request'), description: t('Report maintenance issue'), icon: WrenchScrewdriverIcon, href: '/maintenance/new' },
    // payments are taken on a folio: open Billing, choose the folio, Add Payment
    { title: t('Process Payment'), description: t('Record a payment on a folio'), icon: CreditCardIcon, href: '/billing', extra: can('billing.payment') },
  ];
  const quickActions = allActions.filter((a) => allowed(a.href) && a.extra !== false);

  const recentActivities = ([
    { action: t('Upcoming arrivals'), link: '/reservations?status=CONFIRMED', icon: CalendarDaysIcon },
    { action: t('Pending check-outs'), link: '/reservations?status=CHECKED_IN', icon: ArrowRightStartOnRectangleIcon },
    { action: t('Dirty rooms'), link: '/housekeeping', icon: SparklesIcon },
    { action: t('Open maintenance'), link: '/maintenance', icon: ExclamationTriangleIcon },
    { action: t('Open folios'), link: '/billing', icon: ReceiptPercentIcon },
    { action: t('Night audit'), link: '/night-audit', icon: MoonIcon },
  ] as { action: string; link: string; icon: Icon }[]).filter((a) => allowed(a.link));

  const reportLinks = ([
    { href: '/reports/revenue', icon: ChartBarIcon, label: t('Revenue Report') },
    { href: '/reports/occupancy', icon: PresentationChartLineIcon, label: t('Occupancy Report') },
    { href: '/reports/guests', icon: UsersIcon, label: t('Guest Analytics') },
    { href: '/reports/export', icon: ArrowUpTrayIcon, label: t('Export Center') },
  ] as { href: string; icon: Icon; label: string }[]).filter((l) => allowed(l.href));

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={BoltIcon}
          title={t('Quick Actions')}
          subtitle={t('Fast access to common front desk operations')}
        />

        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        {/* Quick Stats */}
        <StatGrid>
          {loading
            ? [t('Check-ins Today'), t('Check-outs Today'), t('Available Rooms'), t('Pending Tasks')].map((l) => (
                <StatCard key={l} label={l} value="—" />
              ))
            : stats.map((stat, index) => (
                <StatCard key={index} label={stat.label} value={stat.value} tone={STAT_TONES[stat.color] ?? 'default'} />
              ))}
        </StatGrid>

        {/* Quick Actions Grid */}
        {quickActions.length > 0 && (
          <div className={cardClass}>
            <p className={sectionTitle}>{t('Quick Actions')}</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {quickActions.map((action) => (
                <button
                  key={action.title}
                  onClick={() => router.push(action.href)}
                  className="p-5 border border-slate-100 rounded-xl bg-slate-50/60 hover:bg-brand-50 hover:border-brand-200 transition-colors text-left"
                >
                  <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center mb-3">
                    <action.icon className="w-5 h-5 text-brand-600" />
                  </div>
                  <h3 className="font-semibold text-slate-800 mb-1">{action.title}</h3>
                  <p className="text-sm text-slate-500">{action.description}</p>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Recent Activities & Quick Links */}
        {(recentActivities.length > 0 || reportLinks.length > 0) && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {recentActivities.length > 0 && (
              <div className={cardClass}>
                <p className={sectionTitle}>{t('Attention Needed')}</p>
                <div className="space-y-2">
                  {recentActivities.map((activity) => (
                    <LinkRow key={activity.action} href={activity.link} icon={activity.icon} label={activity.action} />
                  ))}
                </div>
              </div>
            )}

            {reportLinks.length > 0 && (
              <div className={cardClass}>
                <p className={sectionTitle}>{t('Reports & Analytics')}</p>
                <div className="space-y-2">
                  {reportLinks.map((l) => <LinkRow key={l.href} href={l.href} icon={l.icon} label={l.label} />)}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </Layout>
  );
}
