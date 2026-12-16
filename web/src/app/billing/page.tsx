'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { usePermissions } from '@/contexts/AuthContext';
import Link from 'next/link';
import { formatMoney } from '@/lib/format';
import { parseLocalDate, showDate } from '@/lib/dates';
import clsx from 'clsx';
import {
  BuildingOffice2Icon,
  ChevronRightIcon,
  CreditCardIcon,
  PlusIcon,
  ChartBarIcon,
  MagnifyingGlassIcon,
  DocumentTextIcon,
  ChevronLeftIcon,
  Squares2X2Icon,
  FolderOpenIcon,
  LockClosedIcon,
  CheckCircleIcon,
  ReceiptPercentIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState, btnSecondary, btnPrimary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import { t, tCode } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

interface Folio {
  id: number;
  folio_number: string;
  folio_type: string;
  status: string;
  guest_name: string;
  room_number: string;
  total_charges: string;
  total_payments: string;
  balance: string;
  amount_due: string;
  open_date: string;
  close_date: string | null;
}

const STATUS_COLORS: Record<string, string> = {
  OPEN:     'bg-blue-50 text-blue-700 border-blue-200',
  CLOSED:   'bg-emerald-50 text-emerald-700 border-emerald-200',
  SETTLED:  'bg-slate-50 text-slate-600 border-slate-200',
};

function StatusBadge({ status }: { status: string }) {
  return (
    <span className={clsx('inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold border', STATUS_COLORS[status] || 'bg-slate-50 text-slate-500 border-slate-200')}>
      {tCode(status)}
    </span>
  );
}

export default function BillingPage() {
  const router = useRouter();
  const { can } = usePermissions();
  const [error, setError] = useState('');
  const [folios, setFolios] = useState<Folio[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const perPage = 10;

  useEffect(() => {
    load();
  }, [statusFilter]);

  const asking = useLatest();
  const load = async (q?: string) => {
    const current = asking();
    try {
      setLoading(true);
      setError('');
      const params: Record<string, string> = {};
      if (statusFilter) params.status = statusFilter;
      if (q !== undefined) params.search = q;
      else if (search) params.search = search;
      const resp = await api.get('/api/v1/billing/folios/', { params });
      if (!current()) return;
      setFolios(resp.data.results ?? resp.data);
      setPage(1);
    } catch (err) {
      if (current()) setError(apiErrorMessage(err, t('Failed to load folios.')));
    } finally {
      if (current()) setLoading(false);
    }
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    load(search);
  };

  const totalPages = Math.max(1, Math.ceil(folios.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = folios.slice((safePage - 1) * perPage, safePage * perPage);

  const dueOf = (f: Folio) => Number(f.amount_due ?? f.balance);
  // What guests owe; a guest the hotel owes money to does not make another one's debt smaller.
  const totalBalance = folios.reduce((s, f) => s + Math.max(0, dueOf(f)), 0);
  const totalCredit  = folios.reduce((s, f) => s + Math.max(0, -dueOf(f)), 0);
  const openCount   = folios.filter(f => f.status === 'OPEN').length;

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <PageHeader
          icon={CreditCardIcon}
          title={t('Billing')}
          subtitle={folios.length === 1 ? t('1 folio') : t('{count} folios', { count: folios.length })}
          actions={<>
            <Link href="/billing/fiscal-receipts" className={btnSecondary}>
              <ReceiptPercentIcon className="w-4 h-4" /> {t('Missing TRA receipts')}
            </Link>
            {can('reports.financial') && (
              <Link href="/billing/reports" className={btnSecondary}>
                <ChartBarIcon className="w-4 h-4" /> {t('Reports')}
              </Link>
            )}
            <Link href="/billing/companies" className={btnSecondary}>
              <BuildingOffice2Icon className="w-4 h-4" /> {t('Company Accounts')}
            </Link>
            {/* creating a folio needs billing.edit, and picking its guest guests.view */}
            {can('billing.edit') && can('guests.view') && (
              <Link href="/billing/new" className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> {t('New Folio')}
              </Link>
            )}
          </>}
        />

        {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

        {/* Quick stats */}
        <StatGrid cols={3}>
          <StatCard label={t('Total Outstanding')} value={`${formatMoney(totalBalance)}`} tone="violet"
            hint={totalCredit > 0 ? t('The hotel owes guests {amount}', { amount: formatMoney(totalCredit) }) : undefined} />
          <StatCard label={t('Open Folios')} value={openCount} tone="brand" />
          <StatCard label={t('Total Folios')} value={folios.length} />
        </StatGrid>

        {/* Status tabs */}
        <Tabs
          active={statusFilter}
          onChange={setStatusFilter}
          tabs={[
            { key: '', label: t('All'), icon: Squares2X2Icon },
            { key: 'OPEN', label: t('Open'), icon: FolderOpenIcon },
            { key: 'CLOSED', label: t('Closed'), icon: LockClosedIcon },
            { key: 'SETTLED', label: t('Settled'), icon: CheckCircleIcon },
          ]}
        />

        {/* Search */}
        <form data-filter onSubmit={handleSearch} className="flex gap-2 max-w-xl">
          <div className="relative flex-1">
            <MagnifyingGlassIcon className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('Search folio number or guest…')}
              className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-400"
            />
          </div>
          <button type="submit" className={btnSecondary}>{t('Search')}</button>
        </form>

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : folios.length === 0 ? (
          <EmptyState icon={DocumentTextIcon} title={t('No folios found')} />
        ) : (
          <>
            <TableCard>
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    {[t('Folio #'), t('Guest'), t('Room'), t('Charges with tax'), t('Payments'), t('Balance'), t('Status'), t('Opened')].map(h => (
                      <th key={h} className={thClass}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((f) => (
                    <tr key={f.id}
                      className={clsx(trClass, 'cursor-pointer')}
                      onClick={() => router.push(`/billing/${f.id}`)}>
                      <td className={tdClass}>
                        {/* (a link: the row itself cannot be reached with the keyboard) */}
                        <Link href={`/billing/${f.id}`} onClick={(e) => e.stopPropagation()}
                          className="font-mono text-xs font-semibold text-brand-700 bg-brand-50 px-2 py-0.5 rounded-md">{f.folio_number}</Link>
                      </td>
                      <td className={clsx(tdClass, 'font-medium text-slate-800')}>{f.guest_name}</td>
                      <td className={clsx(tdClass, 'text-slate-500')}>{f.room_number || '—'}</td>
                      <td className={clsx(tdClass, 'text-slate-700')}>{formatMoney(Number(f.balance) + Number(f.total_payments))}</td>
                      <td className={clsx(tdClass, 'text-emerald-700')}>{formatMoney(f.total_payments)}</td>
                      <td className={tdClass}>
                        <span className={clsx('font-bold', Number(f.amount_due ?? f.balance) > 0 ? 'text-red-600' : 'text-emerald-600')}>
                          {formatMoney(f.amount_due ?? f.balance)}
                        </span>
                      </td>
                      <td className={tdClass}><StatusBadge status={f.status} /></td>
                      <td className={clsx(tdClass, 'text-slate-400 text-xs')}>{showDate(parseLocalDate(f.open_date))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableCard>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
                <span className="text-sm text-slate-500">
                  {t('{start}–{end} of {total}', { start: (safePage - 1) * perPage + 1, end: Math.min(safePage * perPage, folios.length), total: folios.length })}
                </span>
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
    </Layout>
  );
}
