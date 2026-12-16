'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { downloadCsv } from '@/lib/csv';
import { format } from 'date-fns';
import {
  ClipboardDocumentListIcon, ArrowDownTrayIcon, DocumentArrowDownIcon,
  MagnifyingGlassIcon, ChevronLeftIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, TableCard, LoadingState, EmptyState, Toast,
  btnPrimary, btnSecondary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { hotelTime, toLocalDateString } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';
import { describeLog } from '@/lib/auditText';

interface AuditLog {
  id: number;
  user: number;
  user_email: string;
  user_name: string;
  action: string;
  action_display: string;
  model_name: string;
  object_id: string;
  description: string;
  ip_address: string;
  user_agent: string;
  timestamp: string;
}

/** Names of the server's models, as the log stores them. */
const MODELS: Record<string, string> = {
  user: msg('User'), property: msg('Property'), systemsetting: msg('Property settings'),
  customrole: msg('Custom role'), rolepermissionset: msg('Role permissions'),
  reservation: msg('Reservation'), guest: msg('Guest'), guestdocument: msg('Guest document'),
  room: msg('Room'), checkin: msg('Check-in'), folio: msg('Folio'), foliocharge: msg('Charge'),
  invoice: msg('Invoice'), payment: msg('Payment'), fiscalreceipt: msg('TRA receipt'),
  housekeepingtask: msg('Housekeeping task'), activitylog: msg('Audit log'),
  emaillog: msg('Email message'), smslog: msg('SMS message'),
  foliodiscount: msg('Discount'), companyaccount: msg('Company account'), companysettlement: msg('Company payment'),
  cashiershift: msg('Cashier shift'), exchangerate: msg('Exchange rate'), checkout: msg('Check-out'),
  propertychannel: msg('Booking site'), poslink: msg('Restaurant'), linksettings: msg('Room charges'), staysettings: msg('Room charges'),
  employee: msg('Employee'), payrun: msg('Pay run'), payslip: msg('Payslip'), payitem: msg('Allowance or deduction'),
  staffloan: msg('Salary advance'), rateset: msg('Payroll rates'), payrollsettings: msg('Payroll settings'),
};

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [filters, setFilters] = useState({
    user: '',
    action: '',
    model_name: '',
    start_date: '',
    end_date: '',
  });
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    loadLogs();
  }, [page, filters]); // eslint-disable-line react-hooks/exhaustive-deps

  const asking = useLatest();
  const loadLogs = async () => {
    const current = asking();
    setLoading(true);
    try {
      const params = {
        page,
        page_size: 20,
        ...Object.fromEntries(Object.entries(filters).filter(([_, v]) => v !== '')),
      };

      const response = await api.get('/api/v1/accounts/activity-logs/', { params });
      if (!current()) return;
      setLogs(response.data.results || response.data);
      setTotalPages(Math.ceil((response.data.count || 1) / 20));
    } catch (err) {
      if (current()) showToast(apiErrorMessage(err, t('Failed to load audit logs')), false);
    } finally {
      if (current()) setLoading(false);
    }
  };

  /** Other filters start at their first page: page 3 of the old list may not exist in the new one. */
  const changeFilters = (next: typeof filters) => { setFilters(next); setPage(1); };

  const handleSearch = () => {
    // Let useEffect handle the fetch — just reset to page 1
    // If already on page 1, manually trigger since page state won't change
    if (page === 1) {
      loadLogs();
    } else {
      setPage(1);
    }
  };

  const handleReset = () => {
    setFilters({
      user: '',
      action: '',
      model_name: '',
      start_date: '',
      end_date: '',
    });
    if (page !== 1) {
      setPage(1);
    }
    // useEffect fires because filters reference always changes
  };

  const actionTypes = [
    { value: '', label: t('All Actions') },
    { value: 'CREATE', label: t('Create') },
    { value: 'UPDATE', label: t('Update') },
    { value: 'DELETE', label: t('Delete') },
    { value: 'LOGIN', label: t('Login') },
    { value: 'LOGOUT', label: t('Logout') },
    { value: 'VIEW', label: t('View') },
    { value: 'PRINT', label: t('Print') },
    { value: 'EXPORT', label: t('Export') },
  ];

  const resourceTypes = [
    { value: '', label: t('All Resources') },
    { value: 'reservation', label: t('Reservation') },
    { value: 'guest', label: t('Guest') },
    { value: 'room', label: t('Room') },
    { value: 'invoice', label: t('Invoice') },
    { value: 'payment', label: t('Payment') },
    { value: 'user', label: t('User') },
    { value: 'property', label: t('Property') },
  ];

  const handleExport = async () => {
    try {
      const params: Record<string, string> = {};
      if (filters.action) params.action = filters.action;
      if (filters.start_date) params.start_date = filters.start_date;
      if (filters.end_date) params.end_date = filters.end_date;
      if (filters.user) params.user = filters.user;
      if (filters.model_name) params.model_name = filters.model_name;

      const response = await api.get('/api/v1/accounts/activity-logs/export/', { params });
      const exportedLogs: AuditLog[] = response.data.logs || [];

      downloadCsv(`audit-logs-${toLocalDateString()}.csv`,
        ['ID', t('Timestamp'), t('User'), t('Email'), t('Action'), t('Resource'), `${t('Resource')} ID`, t('Details'), t('IP Address')],
        exportedLogs.map((log) => [
          log.id, format(hotelTime(log.timestamp), 'yyyy-MM-dd HH:mm:ss'), log.user_name, log.user_email,
          t(log.action_display || log.action), t(MODELS[log.model_name?.toLowerCase()] ?? log.model_name), log.object_id, describeLog(log.description ?? ''), log.ip_address,
        ]));
      showToast(exportedLogs.length === 1 ? t('Exported 1 log') : t('Exported {count} logs', { count: exportedLogs.length }));
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to export audit logs')), false);
    }
  };

  const getActionBadge = (action: string) => {
    const colors: { [key: string]: string } = {
      create: 'bg-green-100 text-green-800',
      update: 'bg-blue-100 text-blue-800',
      delete: 'bg-red-100 text-red-800',
      login: 'bg-purple-100 text-purple-800',
      logout: 'bg-gray-100 text-gray-800',
      view: 'bg-yellow-100 text-yellow-800',
      print: 'bg-orange-100 text-orange-800',
      export: 'bg-teal-100 text-teal-800',
    };

    return (
      <span
        className={`inline-flex items-center whitespace-nowrap px-2.5 py-0.5 rounded-full text-xs font-medium ${
          colors[action.toLowerCase()] || 'bg-gray-100 text-gray-800'
        }`}
      >
        {t(action)}
      </span>
    );
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={ClipboardDocumentListIcon}
          title={t('Audit Logs')}
          subtitle={t('Track all system activity and changes')}
          actions={<>
            <button onClick={handleExport} className={btnSecondary}>
              <ArrowDownTrayIcon className="w-4 h-4" /> {t('Export CSV')}
            </button>
          </>}
        />

        {/* Filters */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
            <div>
              <label className={labelClass}>{t('User Email')}</label>
              <input
                className={inputClass}
                value={filters.user}
                onChange={(e) => changeFilters({ ...filters, user: e.target.value })}
                placeholder="user@example.com"
              />
            </div>

            <div>
              <label className={labelClass}>{t('Action')}</label>
              <select
                className={inputClass}
                value={filters.action}
                onChange={(e) => changeFilters({ ...filters, action: e.target.value })}
              >
                {actionTypes.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>{t('Resource Type')}</label>
              <select
                className={inputClass}
                value={filters.model_name}
                onChange={(e) => changeFilters({ ...filters, model_name: e.target.value })}
              >
                {resourceTypes.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>{t('Start Date')}</label>
              <input
                type="date"
                className={inputClass}
                value={filters.start_date}
                onChange={(e) => changeFilters({ ...filters, start_date: e.target.value })}
              />
            </div>

            <div>
              <label className={labelClass}>{t('End Date')}</label>
              <input
                type="date"
                className={inputClass}
                value={filters.end_date}
                onChange={(e) => changeFilters({ ...filters, end_date: e.target.value })}
              />
            </div>
          </div>

          <div className="flex gap-3 mt-4">
            <button onClick={handleSearch} className={btnPrimary}>
              <MagnifyingGlassIcon className="w-4 h-4" /> {t('Search')}
            </button>
            <button onClick={handleReset} className={btnSecondary}>
              {t('Reset Filters')}
            </button>
          </div>
        </div>

        {/* Audit Logs Table */}
        {loading ? (
          <LoadingState />
        ) : logs.length === 0 ? (
          <EmptyState icon={ClipboardDocumentListIcon} title={t('No audit logs found')} text={t('Try adjusting the filters.')} />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Timestamp')}</th>
                  <th className={thClass}>{t('User')}</th>
                  <th className={thClass}>{t('Action')}</th>
                  <th className={thClass}>{t('Resource')}</th>
                  <th className={`${thClass} hidden md:table-cell`}>{t('IP Address')}</th>
                  <th className={`${thClass} hidden lg:table-cell`}>{t('Details')}</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {logs.map((log) => (
                  <tr key={log.id} className={trClass}>
                    <td className={`${tdClass} text-xs text-slate-500 whitespace-nowrap`}>
                      {hotelTime(log.timestamp).toLocaleString(dateLocale('en-GB'), { dateStyle: 'medium', timeStyle: 'medium' })}
                    </td>
                    <td className={tdClass}>
                      <div className="font-semibold text-slate-800">{log.user_name}</div>
                      <div className="text-xs text-slate-500">{log.user_email}</div>
                    </td>
                    <td className={tdClass}>{getActionBadge(log.action_display || log.action)}</td>
                    <td className={tdClass}>
                      <div className="font-medium text-slate-700">{t(MODELS[log.model_name?.toLowerCase()] ?? log.model_name)}</div>
                      <div className="text-xs text-slate-500">ID: {log.object_id}</div>
                    </td>
                    <td className={`${tdClass} text-xs text-slate-500 font-mono hidden md:table-cell`}>{log.ip_address}</td>
                    <td className={`${tdClass} hidden lg:table-cell`}>
                      {log.description ? (
                        <span className="text-xs text-slate-600">{describeLog(log.description)}</span>
                      ) : (
                        <span className="text-slate-400 text-xs">-</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}

        {/* Pagination */}
        <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
          <span className="text-sm text-slate-500">
            {t('Page {page} of {total}', { page, total: totalPages })}
          </span>
          <div className="flex items-center gap-1">
            <button onClick={() => setPage(page - 1)} disabled={page === 1}
              className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors" title={t('Previous')}>
              <ChevronLeftIcon className="w-4 h-4" />
            </button>
            <span className="w-8 h-8 rounded-lg text-sm font-semibold bg-brand-600 text-white shadow-sm flex items-center justify-center">{page}</span>
            <button onClick={() => setPage(page + 1)} disabled={page === totalPages}
              className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors" title={t('Next')}>
              <ChevronRightIcon className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </Layout>
  );
}
