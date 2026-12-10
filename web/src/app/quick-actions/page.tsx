'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { useRouter } from 'next/navigation';
import api from '@/lib/api';
import {
  BoltIcon, PencilSquareIcon, ArrowRightOnRectangleIcon, ArrowLeftOnRectangleIcon, BanknotesIcon,
  HomeModernIcon, SparklesIcon, WrenchScrewdriverIcon, CreditCardIcon, CalendarDaysIcon,
  ArrowRightStartOnRectangleIcon, ExclamationTriangleIcon, ReceiptPercentIcon, MoonIcon,
  ChartBarIcon, PresentationChartLineIcon, UsersIcon, ArrowUpTrayIcon, ChevronRightIcon,
  CommandLineIcon,
} from '@heroicons/react/24/outline';
import { PageHeader, StatGrid, StatCard, btnSecondary } from '@/components/ui';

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
    <a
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
    </a>
  );
}

export default function QuickActionsPage() {
  const router = useRouter();
  const [stats, setStats] = useState<QuickStat[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadStats();
  }, []);

  const loadStats = async () => {
    try {
      const response = await api.get('/api/v1/frontdesk/dashboard-stats/');
      setStats([
        { label: 'Check-ins Today', value: response.data.check_ins_today || 0, color: 'green' },
        { label: 'Check-outs Today', value: response.data.check_outs_today || 0, color: 'blue' },
        { label: 'Available Rooms', value: response.data.available_rooms || 0, color: 'purple' },
        { label: 'Pending Tasks', value: response.data.housekeeping_pending || 0, color: 'yellow' },
      ]);
    } catch (error) {
      console.error('Failed to load stats:', error);
    } finally {
      setLoading(false);
    }
  };

  const quickActions: { title: string; description: string; icon: Icon; action: () => void }[] = [
    {
      title: 'New Reservation',
      description: 'Create a new room reservation',
      icon: PencilSquareIcon,
      action: () => router.push('/reservations/new'),
    },
    {
      title: 'Check In Guest',
      description: 'Process guest check-in',
      icon: ArrowRightOnRectangleIcon,
      action: () => router.push('/frontdesk/check-in'),
    },
    {
      title: 'Check Out Guest',
      description: 'Process guest check-out',
      icon: ArrowLeftOnRectangleIcon,
      action: () => router.push('/frontdesk/check-out'),
    },
    {
      title: 'Create Invoice',
      description: 'Generate a new invoice',
      icon: BanknotesIcon,
      action: () => router.push('/billing/new'),
    },
    {
      title: 'Room Status',
      description: 'View all room statuses',
      icon: HomeModernIcon,
      action: () => router.push('/rooms'),
    },
    {
      title: 'Housekeeping Task',
      description: 'Create housekeeping task',
      icon: SparklesIcon,
      action: () => router.push('/housekeeping/new'),
    },
    {
      title: 'Maintenance Request',
      description: 'Report maintenance issue',
      icon: WrenchScrewdriverIcon,
      action: () => router.push('/maintenance/new'),
    },
    {
      title: 'Process Payment',
      description: 'Record a payment',
      icon: CreditCardIcon,
      action: () => router.push('/billing/payments'),
    },
  ];

  const recentActivities: { action: string; link: string; icon: Icon }[] = [
    { action: 'Upcoming arrivals', link: '/reservations?filter=arriving', icon: CalendarDaysIcon },
    { action: 'Pending check-outs', link: '/reservations?filter=departing', icon: ArrowRightStartOnRectangleIcon },
    { action: 'Dirty rooms', link: '/housekeeping?status=pending', icon: SparklesIcon },
    { action: 'Open maintenance', link: '/maintenance?status=open', icon: ExclamationTriangleIcon },
    { action: 'Unpaid invoices', link: '/billing?status=pending', icon: ReceiptPercentIcon },
    { action: 'Night audit', link: '/night-audit', icon: MoonIcon },
  ];

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={BoltIcon}
          title="Quick Actions"
          subtitle="Fast access to common front desk operations"
        />

        {/* Quick Stats */}
        <StatGrid>
          {loading
            ? ['Check-ins Today', 'Check-outs Today', 'Available Rooms', 'Pending Tasks'].map((l) => (
                <StatCard key={l} label={l} value="—" />
              ))
            : stats.map((stat, index) => (
                <StatCard key={index} label={stat.label} value={stat.value} tone={STAT_TONES[stat.color] ?? 'default'} />
              ))}
        </StatGrid>

        {/* Quick Actions Grid */}
        <div className={cardClass}>
          <p className={sectionTitle}>Quick Actions</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {quickActions.map((action, index) => (
              <button
                key={index}
                onClick={action.action}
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

        {/* Recent Activities & Quick Links */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className={cardClass}>
            <p className={sectionTitle}>Attention Needed</p>
            <div className="space-y-2">
              {recentActivities.map((activity, index) => (
                <LinkRow key={index} href={activity.link} icon={activity.icon} label={activity.action} />
              ))}
            </div>
          </div>

          <div className={cardClass}>
            <p className={sectionTitle}>Reports &amp; Analytics</p>
            <div className="space-y-2">
              <LinkRow href="/reports/revenue" icon={ChartBarIcon} label="Revenue Report" />
              <LinkRow href="/reports/occupancy" icon={PresentationChartLineIcon} label="Occupancy Report" />
              <LinkRow href="/reports/guests" icon={UsersIcon} label="Guest Analytics" />
              <LinkRow href="/reports/export" icon={ArrowUpTrayIcon} label="Export Center" />
            </div>
          </div>
        </div>

        {/* Keyboard Shortcuts Hint */}
        <div className={cardClass}>
          <div className="flex items-center justify-between gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                <CommandLineIcon className="w-5 h-5 text-brand-600" />
              </div>
              <div>
                <h3 className="font-semibold text-slate-800">Pro Tip</h3>
                <p className="text-sm text-slate-500">Use keyboard shortcuts for faster navigation</p>
              </div>
            </div>
            <button className={btnSecondary}>
              View Shortcuts
            </button>
          </div>
        </div>
      </div>
    </Layout>
  );
}
