'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { moneyOrDash } from '@/lib/format';
import { format } from 'date-fns';
import clsx from 'clsx';
import {
  CheckCircleIcon,
  ClockIcon,
  MoonIcon,
} from '@heroicons/react/24/outline';
import ReceivedByCurrency from '@/components/billing/ReceivedByCurrency';
import { RestaurantLine, receivedNote } from '@/components/billing/RestaurantFigures';
import { PageHeader, StatGrid, StatCard, ConfirmDialog, Toast, inputClass } from '@/components/ui';
import { hotelTime, showDate, parseLocalDate } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

export default function NightAuditPage() {
  const { can, actingProperty } = useAuth();
  const canRun = can('night_audit.run');
  const canReports = can('reports.view');
  // Revenue / payment figures: reports.financial only (the server sends null otherwise).
  const financial = can('reports.financial');
  // Running today's audit before the cutoff hour (force=true): night_audit.force only.
  const canForce = can('night_audit.force');
  const [loading, setLoading] = useState(false);
  const [auditDate, setAuditDate] = useState(format(hotelTime(), 'yyyy-MM-dd'));
  const [summary, setSummary] = useState<any>(null);
  const [existingAudit, setExistingAudit] = useState<any>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  // null = closed; otherwise whether the run overrides the cutoff hour (force=true).
  const [confirmRun, setConfirmRun] = useState<null | { force: boolean }>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 4000);
  };

  const askingStatus = useLatest();
  const loadAuditStatus = async (date: string) => {
    const current = askingStatus();
    try {
      const resp = await api.get('/api/v1/reports/night-audits/', { params: { business_date: date } });
      if (!current()) return;
      const allList: any[] = resp.data.results ?? resp.data;
      const forDate = allList.filter((a: any) => a.business_date === date);
      setExistingAudit(forDate.length > 0 ? forDate[0] : null);
    } catch (err) {
      if (!current()) return;
      setExistingAudit(null);
      showToast(apiErrorMessage(err, t('Could not load the night audit.')), false);
    }
  };

  const askingSummary = useLatest();
  const loadSummary = async () => {
    const current = askingSummary();
    // The daily figures come from the reports module.
    if (!canReports) return;
    try {
      const response = await api.get('/api/v1/reports/daily/', { params: { date: auditDate } });
      if (!current()) return;
      const d = response.data;
      const parts = [d.room_revenue, d.fb_revenue, d.other_revenue];
      setSummary({
        ...d,
        // The total of the three lines above it (before the audit the server's own total is money received).
        total_revenue: parts.some((v) => v == null) ? d.total_revenue : parts.reduce((sum, v) => sum + Number(v), 0),
        total_checkins: d.arrivals ?? d.total_checkins ?? 0,
        total_checkouts: d.departures ?? d.total_checkouts ?? 0,
        occupied_rooms: d.in_house ?? d.occupied_rooms ?? 0,
        available_rooms: d.total_rooms != null && d.rooms_sold != null
          ? d.total_rooms - d.rooms_sold
          : (d.available_rooms ?? 0),
        fnb_revenue: d.fb_revenue ?? d.fnb_revenue ?? null,
      });
    } catch (err) {
      if (!current()) return;
      setSummary(null);   // not the numbers of another day
      showToast(apiErrorMessage(err, t('Could not load the daily summary.')), false);
    }
  };

  useEffect(() => {
    loadSummary();
    loadAuditStatus(auditDate);
  }, [auditDate]);

  const runNightAudit = async (force = false) => {
    setConfirmRun(null);
    if (!canRun || (force && !canForce)) return;
    // force is sent only by night_audit.force holders (the server ignores it otherwise).
    const forceBody = force ? { force: true } : {};
    try {
      setLoading(true);
      const existing = await api.get('/api/v1/reports/night-audits/', { params: { business_date: auditDate } });
      const allList: any[] = existing.data.results ?? existing.data;
      const list = allList.filter((a: any) => a.business_date === auditDate);
      const pending = list.find((a: any) => a.status === 'PENDING' || a.status === 'ROLLED_BACK');
      const inProgress = list.find((a: any) => a.status === 'IN_PROGRESS');
      const alreadyCompleted = list.find((a: any) => a.status === 'COMPLETED');

      if (alreadyCompleted) {
        showToast(t('This night audit is already completed for this date.'), false);
        await loadAuditStatus(auditDate);
        return;
      }

      if (inProgress) {
        await api.post(`/api/v1/reports/night-audits/${inProgress.id}/complete/`);
      } else {
        let auditId: number;
        if (pending) {
          auditId = pending.id;
        } else {
          const createResp = await api.post('/api/v1/reports/night-audits/', {
            business_date: auditDate,
            property: actingProperty?.id,
            ...forceBody,
          });
          auditId = createResp.data.id;
        }
        await api.post(`/api/v1/reports/night-audits/${auditId}/start/`, forceBody);
        await api.post(`/api/v1/reports/night-audits/${auditId}/complete/`);
      }

      showToast(t('Night audit completed successfully!'));
      await loadSummary();
      await loadAuditStatus(auditDate);
    } catch (error: any) {
      showToast(t('Failed: {reason}', { reason: apiErrorMessage(error, t('Unknown error')) }), false);
    } finally {
      setLoading(false);
    }
  };

  const restaurant = summary ?? existingAudit ?? {};
  const isCompleted = existingAudit?.status === 'COMPLETED';
  // A rolled-back audit cannot be started again (the server refuses), nor can a second
  // audit be created for the same business date.
  const isRolledBack = existingAudit?.status === 'ROLLED_BACK';
  // Today's audit normally waits for the cutoff hour; night_audit.force may run it early.
  const isToday = auditDate === format(hotelTime(), 'yyyy-MM-dd');
  const isInProgress = existingAudit?.status === 'IN_PROGRESS';
  const isPending = !existingAudit || existingAudit?.status === 'PENDING';

  const statusColor = isCompleted
    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
    : isInProgress
    ? 'bg-blue-50 text-blue-700 border-blue-200'
    : 'bg-amber-50 text-amber-700 border-amber-200';

  const statusLabel = isCompleted ? t('Completed') : isRolledBack ? t('Rolled Back') : isInProgress ? t('In Progress') : t('Pending');

  const checklist = [
    { label: t('No-shows processed'),  done: existingAudit?.no_shows_processed },
    { label: t('Room rates posted'),   done: existingAudit?.room_rates_posted },
    { label: t('Departures checked'),  done: existingAudit?.departures_checked },
    { label: t('Folios settled'),      done: existingAudit?.folios_settled },
    { label: t('Audit completed'),     done: isCompleted },
  ];

  const doneCount = checklist.filter((c) => c.done).length;

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={MoonIcon}
          title={t('Night Audit')}
          subtitle={<>
            {t('Business date:')}{' '}
            <span className="font-medium text-slate-700">
              {showDate(parseLocalDate(auditDate))}
            </span>
            {existingAudit && (
              <span className={clsx('ml-2 inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold border', statusColor)}>
                {statusLabel}
              </span>
            )}
          </>}
          actions={
            <div className="flex items-center gap-2">
              <label className="text-sm text-slate-500 font-medium whitespace-nowrap">{t('Audit Date')}</label>
              <input
                type="date"
                value={auditDate}
                onChange={(e) => setAuditDate(e.target.value)}
                className={inputClass}
              />
            </div>
          }
        />

        {/* Completed banner */}
        {isCompleted && (
          <div className="flex items-center gap-3 px-5 py-4 bg-emerald-50 border border-emerald-200 rounded-2xl">
            <CheckCircleIcon className="w-6 h-6 text-emerald-600 flex-shrink-0" />
            <div>
              <p className="font-semibold text-emerald-800">{t('Night Audit Completed')}</p>
              <p className="text-emerald-600 text-sm mt-0.5">
                {t('Closed on {date}', {
                  date: existingAudit.completed_at
                    ? showDate(hotelTime(existingAudit.completed_at), true) : showDate(parseLocalDate(auditDate)),
                })}
                {existingAudit.completed_by_name && ` · ${existingAudit.completed_by_name}`}
              </p>
            </div>
          </div>
        )}

        {/* In-progress banner */}
        {isInProgress && (
          <div className="flex items-center gap-3 px-5 py-4 bg-blue-50 border border-blue-200 rounded-2xl">
            <ClockIcon className="w-6 h-6 text-blue-600 flex-shrink-0 animate-pulse" />
            <div>
              <p className="font-semibold text-blue-800">{t('Audit In Progress')}</p>
              <p className="text-blue-600 text-sm mt-0.5">{t('Steps are running — click the button below to finalise.')}</p>
            </div>
          </div>
        )}

        {/* Top stat cards */}
        <StatGrid cols={financial ? 3 : 2}>
          {financial && <StatCard label={t('Total Revenue')} value={moneyOrDash(summary?.total_revenue)} tone="brand" />}
          <StatCard label={t('Check-ins')} value={summary?.total_checkins ?? 0} tone="violet" />
          <StatCard label={t('Check-outs')} value={summary?.total_checkouts ?? 0} tone="green" />
        </StatGrid>

        {/* Two-column layout: left = details, right = checklist + action */}
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">

          {/* Left column (3/5) */}
          <div className="lg:col-span-3 space-y-5">

            {/* Room Status */}
            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
              <div className="px-6 py-4 border-b border-slate-100">
                <h2 className="font-semibold text-slate-800">{t('Room Status')}</h2>
              </div>
              <div className="grid grid-cols-2 divide-x divide-y divide-slate-100">
                {[
                  { label: t('Occupied'),    value: summary?.occupied_rooms   ?? 0, dot: 'bg-indigo-500' },
                  { label: t('Available'),   value: summary?.available_rooms  ?? 0, dot: 'bg-emerald-500' },
                  { label: t('Dirty'),       value: summary?.dirty_rooms      ?? '—', dot: 'bg-amber-400' },
                  { label: t('Maintenance'), value: summary?.maintenance_rooms ?? '—', dot: 'bg-red-400' },
                ].map(({ label, value, dot }) => (
                  <div key={label} className="px-6 py-5 flex items-center gap-3">
                    <span className={clsx('w-2.5 h-2.5 rounded-full flex-shrink-0', dot)} />
                    <div>
                      <p className="text-xs text-slate-400 font-medium">{label}</p>
                      <p className="text-2xl font-bold text-slate-800 leading-tight">{value}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Financial Summary (reports.financial) */}
            {financial && <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
              <div className="px-6 py-4 border-b border-slate-100">
                <h2 className="font-semibold text-slate-800">{t('Financial Summary')}</h2>
                <p className="text-xs text-slate-400 mt-0.5">{t('All charges for {date}', { date: showDate(parseLocalDate(auditDate)) })}</p>
              </div>
              <div className="px-6 py-4 space-y-3">
                {[
                  { label: t('Room Revenue'),  value: summary?.room_revenue },
                  { label: t('F&B Revenue'),   value: summary?.fnb_revenue },
                  { label: t('Other Revenue'), value: summary?.other_revenue },
                ].map(({ label, value }) => (
                  <div key={label} className="flex items-center justify-between py-1">
                    <span className="text-sm text-slate-500">{label}</span>
                    <span className="text-sm font-semibold text-slate-800">{moneyOrDash(value)}</span>
                  </div>
                ))}
                <div className="flex items-center justify-between pt-3 border-t border-slate-100">
                  <span className="text-sm font-bold text-slate-900">{t('Total Revenue')}</span>
                  <span className="text-base font-bold text-indigo-600">
                    {moneyOrDash(summary?.total_revenue)}
                  </span>
                </div>
                <RestaurantLine figures={restaurant} />
                <div className="flex items-center justify-between pt-3 border-t border-slate-100">
                  <span className="text-sm text-slate-500">{t('Money received')}
                    {receivedNote(restaurant) && <span className="block text-xs text-slate-400">{receivedNote(restaurant)}</span>}
                  </span>
                  <span className="text-sm font-semibold text-slate-800">{moneyOrDash(summary?.money_received)}</span>
                </div>
              </div>
            </div>}

            {financial && <ReceivedByCurrency rows={summary?.received_by_currency ?? existingAudit?.payments_by_currency} note={receivedNote(restaurant)} />}

          </div>

          {/* Right column (2/5) */}
          <div className="lg:col-span-2 space-y-5">

            {/* Pre-Audit Checklist */}
            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
              <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
                <h2 className="font-semibold text-slate-800">{t('Pre-Audit Checklist')}</h2>
                <span className="text-xs font-semibold text-slate-500 bg-slate-100 px-2.5 py-1 rounded-full">
                  {doneCount}/{checklist.length}
                </span>
              </div>
              {/* Progress bar */}
              <div className="h-1 bg-slate-100">
                <div
                  className="h-1 bg-emerald-500 transition-all duration-500"
                  style={{ width: `${(doneCount / checklist.length) * 100}%` }}
                />
              </div>
              <ul className="px-6 py-4 space-y-3">
                {checklist.map(({ label, done }) => (
                  <li key={label} className="flex items-center gap-3">
                    <span className={clsx(
                      'w-5 h-5 rounded-full flex items-center justify-center flex-shrink-0 border-2 transition-colors',
                      done
                        ? 'bg-emerald-500 border-emerald-500'
                        : 'bg-white border-slate-300'
                    )}>
                      {done && (
                        <svg className="w-3 h-3 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                        </svg>
                      )}
                    </span>
                    <span className={clsx('text-sm', done ? 'text-emerald-700 font-medium line-through' : 'text-slate-600')}>
                      {label}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* Action card */}
            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm px-6 py-5">
              {isCompleted ? (
                <div className="flex flex-col items-center gap-2 text-center py-2">
                  <div className="w-12 h-12 rounded-full bg-emerald-100 flex items-center justify-center mb-1">
                    <CheckCircleIcon className="w-7 h-7 text-emerald-600" />
                  </div>
                  <p className="font-semibold text-slate-800">{t('Audit Closed')}</p>
                  <p className="text-xs text-slate-400">
                    {showDate(parseLocalDate(auditDate))}
                  </p>
                </div>
              ) : isRolledBack ? (
                <p className="text-sm text-slate-500">
                  {t('This night audit was rolled back. It cannot be run again from here.')}
                </p>
              ) : !canRun ? (
                <p className="text-sm text-slate-500">
                  {t('View only: running the night audit needs the "Run night audit" permission.')}
                </p>
              ) : (
                <div className="space-y-3">
                  <p className="text-sm text-slate-500">
                    {isInProgress
                      ? t('Audit steps have run. Click below to finalise and close the business day.')
                      : t('Click below to run all audit steps and close the business day.')}
                  </p>
                  <button
                    onClick={() => setConfirmRun({ force: false })}
                    disabled={loading}
                    className={clsx(
                      'w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl text-sm font-semibold transition-colors shadow-sm',
                      loading
                        ? 'bg-slate-200 text-slate-400 cursor-not-allowed'
                        : 'bg-brand-600 hover:bg-brand-700 text-white'
                    )}
                  >
                    {loading ? (
                      <>
                        <span className="w-4 h-4 border-2 border-white/40 border-t-white rounded-full animate-spin" />
                        {t('Running…')}
                      </>
                    ) : (
                      <>
                        <MoonIcon className="w-4 h-4" />
                        {isInProgress ? t('Complete Night Audit') : t('Run Night Audit')}
                      </>
                    )}
                  </button>
                  {canForce && !isInProgress && isToday && (
                    <button
                      onClick={() => setConfirmRun({ force: true })}
                      disabled={loading}
                      className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold border border-amber-300 text-amber-700 hover:bg-amber-50 disabled:opacity-50"
                    >
                      {t('Run now (before cutoff)')}
                    </button>
                  )}
                </div>
              )}
            </div>

          </div>
        </div>

      </div>

      <ConfirmDialog
        open={!!confirmRun}
        title={confirmRun?.force ? t('Run Night Audit Now') : isInProgress ? t('Complete Night Audit') : t('Run Night Audit')}
        message={confirmRun?.force
          ? t("Run today's night audit now, before the cutoff hour? This closes the business day early.")
          : t('Are you sure you want to run the night audit? This will close the business day.')}
        confirmLabel={confirmRun?.force ? t('Run Now') : isInProgress ? t('Complete Audit') : t('Run Audit')}
        danger={!!confirmRun?.force}
        busy={loading}
        onConfirm={() => runNightAudit(!!confirmRun?.force)}
        onCancel={() => setConfirmRun(null)}
      />
    </Layout>
  );
}
