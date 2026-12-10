'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { format } from 'date-fns';
import {
  ClipboardDocumentListIcon, ArrowDownTrayIcon, DocumentArrowDownIcon,
  MagnifyingGlassIcon, ChevronLeftIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, TableCard, LoadingState, EmptyState, Toast,
  btnPrimary, btnSecondary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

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

  const loadLogs = async () => {
    setLoading(true);
    try {
      const params = {
        page,
        page_size: 20,
        ...Object.fromEntries(Object.entries(filters).filter(([_, v]) => v !== '')),
      };

      const response = await api.get('/api/v1/accounts/activity-logs/', { params });
      setLogs(response.data.results || response.data);
      setTotalPages(Math.ceil((response.data.count || 1) / 20));
    } catch {
      showToast('Failed to load audit logs', false);
    } finally {
      setLoading(false);
    }
  };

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
    { value: '', label: 'All Actions' },
    { value: 'CREATE', label: 'Create' },
    { value: 'UPDATE', label: 'Update' },
    { value: 'DELETE', label: 'Delete' },
    { value: 'LOGIN', label: 'Login' },
    { value: 'LOGOUT', label: 'Logout' },
    { value: 'VIEW', label: 'View' },
    { value: 'PRINT', label: 'Print' },
    { value: 'EXPORT', label: 'Export' },
  ];

  const resourceTypes = [
    { value: '', label: 'All Resources' },
    { value: 'reservation', label: 'Reservation' },
    { value: 'guest', label: 'Guest' },
    { value: 'room', label: 'Room' },
    { value: 'invoice', label: 'Invoice' },
    { value: 'payment', label: 'Payment' },
    { value: 'user', label: 'User' },
    { value: 'property', label: 'Property' },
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

      const headers = ['ID', 'Timestamp', 'User', 'Email', 'Action', 'Model', 'Object ID', 'Description', 'IP Address'];
      const rows = exportedLogs.map((log) => [
        log.id,
        log.timestamp,
        `"${(log.user_name || '').replace(/"/g, '""')}"`,
        log.user_email,
        log.action_display || log.action,
        log.model_name,
        log.object_id,
        `"${(log.description || '').replace(/"/g, '""')}"`,
        log.ip_address || '',
      ]);

      const csv = [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `audit-logs-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
      showToast(`Exported ${exportedLogs.length} log${exportedLogs.length !== 1 ? 's' : ''}`);
    } catch {
      showToast('Failed to export audit logs', false);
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
        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${
          colors[action.toLowerCase()] || 'bg-gray-100 text-gray-800'
        }`}
      >
        {action}
      </span>
    );
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={ClipboardDocumentListIcon}
          title="Audit Logs"
          subtitle="Track all system activity and changes"
          actions={<>
            <button onClick={handleExport} className={btnSecondary}>
              <ArrowDownTrayIcon className="w-4 h-4" /> Export CSV
            </button>
            <button onClick={() => showToast('PDF export is not available — please use Export CSV', false)} className={btnSecondary}>
              <DocumentArrowDownIcon className="w-4 h-4" /> Export PDF
            </button>
          </>}
        />

        {/* Filters */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
            <div>
              <label className={labelClass}>User Email</label>
              <input
                className={inputClass}
                value={filters.user}
                onChange={(e) => setFilters({ ...filters, user: e.target.value })}
                placeholder="user@example.com"
              />
            </div>

            <div>
              <label className={labelClass}>Action</label>
              <select
                className={inputClass}
                value={filters.action}
                onChange={(e) => setFilters({ ...filters, action: e.target.value })}
              >
                {actionTypes.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>Resource Type</label>
              <select
                className={inputClass}
                value={filters.model_name}
                onChange={(e) => setFilters({ ...filters, model_name: e.target.value })}
              >
                {resourceTypes.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className={labelClass}>Start Date</label>
              <input
                type="date"
                className={inputClass}
                value={filters.start_date}
                onChange={(e) => setFilters({ ...filters, start_date: e.target.value })}
              />
            </div>

            <div>
              <label className={labelClass}>End Date</label>
              <input
                type="date"
                className={inputClass}
                value={filters.end_date}
                onChange={(e) => setFilters({ ...filters, end_date: e.target.value })}
              />
            </div>
          </div>

          <div className="flex gap-3 mt-4">
            <button onClick={handleSearch} className={btnPrimary}>
              <MagnifyingGlassIcon className="w-4 h-4" /> Search
            </button>
            <button onClick={handleReset} className={btnSecondary}>
              Reset Filters
            </button>
          </div>
        </div>

        {/* Audit Logs Table */}
        {loading ? (
          <LoadingState />
        ) : logs.length === 0 ? (
          <EmptyState icon={ClipboardDocumentListIcon} title="No audit logs found" text="Try adjusting the filters." />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>Timestamp</th>
                  <th className={thClass}>User</th>
                  <th className={thClass}>Action</th>
                  <th className={thClass}>Resource</th>
                  <th className={`${thClass} hidden md:table-cell`}>IP Address</th>
                  <th className={`${thClass} hidden lg:table-cell`}>Details</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {logs.map((log) => (
                  <tr key={log.id} className={trClass}>
                    <td className={`${tdClass} text-xs text-slate-500 whitespace-nowrap`}>
                      {format(new Date(log.timestamp), 'MMM dd, yyyy HH:mm:ss')}
                    </td>
                    <td className={tdClass}>
                      <div className="font-semibold text-slate-800">{log.user_name}</div>
                      <div className="text-xs text-slate-500">{log.user_email}</div>
                    </td>
                    <td className={tdClass}>{getActionBadge(log.action_display || log.action)}</td>
                    <td className={tdClass}>
                      <div className="font-medium text-slate-700 capitalize">{log.model_name}</div>
                      <div className="text-xs text-slate-500">ID: {log.object_id}</div>
                    </td>
                    <td className={`${tdClass} text-xs text-slate-500 font-mono hidden md:table-cell`}>{log.ip_address}</td>
                    <td className={`${tdClass} hidden lg:table-cell`}>
                      {log.description ? (
                        <span className="text-xs text-slate-600">{log.description}</span>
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
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-1">
            <button onClick={() => setPage(page - 1)} disabled={page === 1}
              className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors" title="Previous">
              <ChevronLeftIcon className="w-4 h-4" />
            </button>
            <span className="w-8 h-8 rounded-lg text-sm font-semibold bg-brand-600 text-white shadow-sm flex items-center justify-center">{page}</span>
            <button onClick={() => setPage(page + 1)} disabled={page === totalPages}
              className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors" title="Next">
              <ChevronRightIcon className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </Layout>
  );
}
