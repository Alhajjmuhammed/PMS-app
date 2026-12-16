'use client';

/**
 * The cashier's own shift: opening cash per currency, what must be in the drawer now,
 * counting and closing it, and the shifts before. Nobody needs a shift to take a
 * payment; a hotel that does not use shifts can leave this page alone.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { ArrowPathIcon, CalculatorIcon, PlusIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  DetailSection, EmptyState, FormSection, LoadingState, PageHeader, SlideOver, SlideOverActions, TableCard, Toast,
  btnPrimary, btnSecondary, inputClass, labelClass, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { useAuth, usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { stepFor } from '@/lib/secondCurrency';
import { Drawer, Shift, differenceText, toCents } from '@/lib/shifts';
import { t } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';

interface Method { label: string; count: number; amount: number }

const BASE = '/api/v1/billing/cashier-shifts/';
const PAGE_SIZE = 20;
const when = (value: string) => showDate(hotelTime(value), true);

function Difference({ value: exact, currency }: { value: number; currency: string }) {
  const value = toCents(exact);
  return (
    <span className={clsx('font-semibold', value === 0 ? 'text-emerald-600' : value < 0 ? 'text-red-600' : 'text-amber-700')}>
      {differenceText(value, currency)}
    </span>
  );
}

/** The drawer, one block per currency: readable on a phone and on a wide screen. */
function DrawerCards({ rows, stacked }: { rows: Drawer[]; stacked?: boolean }) {
  return (
    <div className={clsx('grid gap-4', rows.length > 1 && !stacked && 'sm:grid-cols-2')}>
      {rows.map((d) => (
        <div key={d.currency} className="rounded-2xl border border-slate-100 bg-white px-5 py-4 shadow-sm">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Cash in {currency}', { currency: d.currency })}</p>
          <p className="mt-1 text-2xl font-bold text-slate-800">{formatMoney(d.expected, d.currency)}</p>
          <p className="text-xs text-slate-400">{d.counted === null ? t('must be in the drawer now') : t('had to be in the drawer')}</p>
          <dl className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-sm text-slate-600">
            <div className="flex justify-between gap-3"><dt>{t('At the start')}</dt><dd>{formatMoney(d.opening, d.currency)}</dd></div>
            <div className="flex justify-between gap-3"><dt>{t('Received, refunds taken off')}</dt><dd>{formatMoney(d.received, d.currency)}</dd></div>
            {d.counted !== null && (
              <>
                <div className="flex justify-between gap-3"><dt>{t('Counted')}</dt><dd>{formatMoney(d.counted, d.currency)}</dd></div>
                <div className="flex justify-between gap-3">
                  <dt>{t('Difference')}</dt><dd><Difference value={Number(d.difference)} currency={d.currency} /></dd>
                </div>
              </>
            )}
          </dl>
        </div>
      ))}
    </div>
  );
}

export default function CashierPage() {
  const { user } = useAuth();
  const { can } = usePermissions();
  const [shift, setShift] = useState<Shift | null | undefined>(undefined);   // undefined: not loaded yet
  const [history, setHistory] = useState<{ count: number; results: Shift[] }>({ count: 0, results: [] });
  const [page, setPage] = useState(1);
  const [loadError, setLoadError] = useState('');
  const [currencies, setCurrencies] = useState<string[]>([]);
  const [panel, setPanel] = useState<'none' | 'open' | 'close'>('none');
  const [closing, setClosing] = useState<Shift | null>(null);
  const [viewing, setViewing] = useState<{ shift: Shift; methods: Method[] | null } | null>(null);
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 4000);
  };

  const asking = useLatest();
  const load = useCallback(async () => {
    const current = asking();
    try {
      const [mine, all] = await Promise.all([
        api.get(`${BASE}current/`).then((r) => r.data, (err) => {
          if (err?.response?.status === 404) return null;   // no open shift
          throw err;
        }),
        api.get(BASE, { params: { page, page_size: PAGE_SIZE } }).then((r) => r.data),
      ]);
      if (!current()) return;
      setShift(mine);
      setHistory({ count: all.count ?? 0, results: all.results ?? [] });
      setLoadError('');
    } catch (err) {
      if (current()) setLoadError(apiErrorMessage(err, t('Failed to load the shifts')));
    }
  }, [page, asking]);

  useEffect(() => { load(); }, [load]);
  // What must be in the drawer changes with every payment: look again when somebody comes back to the page.
  useEffect(() => {
    const again = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', again);
    const timer = setInterval(again, 60000);
    return () => { document.removeEventListener('visibilitychange', again); clearInterval(timer); };
  }, [load]);

  const begin = (next: 'open' | 'close') => {
    setAmounts({});
    setNotes('');
    setError('');
    setPanel(next);
  };

  const startOpen = async () => {
    try {
      setCurrencies((await api.get<{ currencies: string[] }>(`${BASE}open/`)).data.currencies);
      begin('open');
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load the currencies')), false);
    }
  };

  const startClose = async (id: number) => {
    try {
      setClosing((await api.get<Shift>(`${BASE}${id}/`)).data);   // up to this moment
      setViewing(null);
      begin('close');
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load the shift')), false);
    }
  };

  const view = async (s: Shift) => {
    setViewing({ shift: s, methods: null });
    if (!can('cashier.reconcile')) return;
    try {
      const { data } = await api.get(`${BASE}${s.id}/summary/`);
      const methods = (Object.values(data.summary.by_method) as Method[]).filter((m) => m.count > 0);
      setViewing((v) => (v?.shift.id === s.id ? { ...v, methods } : v));
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load the summary')), false);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError('');
    try {
      const [own, ...others] = panel === 'open' ? currencies : closing!.cash.map((d) => d.currency);
      const rest = Object.fromEntries(others.filter((c) => amounts[c]).map((c) => [c, amounts[c]]));
      if (panel === 'open') {
        await api.post(`${BASE}open/`, { opening_balance: amounts[own] || '0', opening_other: rest, notes });
        showToast(t('Shift opened'));
      } else {
        await api.post(`${BASE}${closing!.id}/close/`, { closing_balance: amounts[own], other_balances: rest, notes });
        showToast(t('Shift closed'));
      }
      setPanel('none');
      await load();
    } catch (err) {
      setError(apiErrorMessage(err, t('Failed to save the shift')));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  const closePanel = useCallback(() => setPanel('none'), []);
  const closeView = useCallback(() => setViewing(null), []);
  const mayClose = (s: Shift) => s.is_open && (s.user === user?.id || can('cashier.close_others'));
  const off = panel === 'close' && !!closing
    && closing.cash.some((d) => amounts[d.currency] && Number(amounts[d.currency]) !== Number(d.expected));
  const pages = Math.ceil(history.count / PAGE_SIZE);

  const amountField = (currency: string, label: string, required: boolean) => (
    <div key={currency}>
      <label className={labelClass} htmlFor={`cash-${currency}`}>{label}{required && ' *'}</label>
      <input id={`cash-${currency}`} type="number" inputMode="decimal" min="0" step={stepFor(currency)} required={required}
        value={amounts[currency] ?? ''} className={inputClass}
        onChange={(e) => setAmounts((a) => ({ ...a, [currency]: e.target.value }))} />
    </div>
  );
  const notesField = (label: string, required: boolean) => (
    <div>
      <label className={labelClass} htmlFor="shift-notes">{label}{required && ' *'}</label>
      <textarea id="shift-notes" rows={3} maxLength={1000} required={required} value={notes}
        onChange={(e) => setNotes(e.target.value)} className={inputClass} />
    </div>
  );
  const errorBox = error && (
    <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>
  );

  return (
    <Layout>
      <div className="space-y-5 p-5 lg:p-6">
        <Toast toast={toast} />
        <PageHeader
          icon={CalculatorIcon}
          title={t('Cashier Shifts')}
          subtitle={t('Count the cash you take from start to end of your work')}
          actions={<>
            <button onClick={load} className={btnSecondary}><ArrowPathIcon className="h-4 w-4" /> {t('Refresh')}</button>
            {shift === null && (
              <button onClick={startOpen} className={btnPrimary}><PlusIcon className="h-4 w-4" /> {t('Open Shift')}</button>
            )}
            {shift && <button onClick={() => startClose(shift.id)} className={btnPrimary}>{t('Count and Close')}</button>}
          </>}
        />

        {loadError && (
          <p className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{loadError}</p>
        )}
        {shift === undefined && !loadError && <LoadingState />}
        {shift === null && (
          <div className="rounded-2xl border border-slate-100 bg-white px-5 py-4 text-sm text-slate-600 shadow-sm">
            <p className="font-semibold text-slate-800">{t('You have no open shift.')}</p>
            <p className="mt-1">
              {t('Shifts are optional: payments can be taken without one. With an open shift, the cash you record is added up here and compared with what you count at the end.')}
            </p>
          </div>
        )}
        {shift && (
          <section className="space-y-3">
            <p className="text-sm text-slate-500">{t('Your shift is open since {date}.', { date: when(shift.shift_start) })}</p>
            <DrawerCards rows={shift.cash} />
            <p className="text-xs text-slate-500">
              {t('Not in the drawer: mobile money {mobile}, cards {cards}. Only payments you recorded on folios and company accounts are counted, not restaurant orders paid at the till.', { mobile: formatMoney(shift.total_mobile_received), cards: formatMoney(shift.total_card_received) })}
            </p>
          </section>
        )}

        <TableCard>
          {history.results.length === 0 ? (
            <EmptyState icon={CalculatorIcon} title={t('No shifts yet.')} />
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  {[t('Cashier'), t('Opened'), t('Closed'), t('Had to be there'), t('Counted'), t('Difference')].map((h, i) => (
                    <th key={h} className={clsx(thClass, i > 2 && 'text-right')}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {history.results.map((s) => {
                  const each = (cell: (d: Drawer) => React.ReactNode) => s.cash.map((d) => <div key={d.currency}>{cell(d)}</div>);
                  return (
                    <tr key={s.id} className={clsx(trClass, 'align-top')}>
                      <td className={tdClass}>
                        <button onClick={() => view(s)} className="text-left font-semibold text-brand-600 hover:text-brand-700">
                          {s.user_name || t('Cashier')}
                        </button>
                      </td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-slate-500')}>{when(s.shift_start)}</td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-slate-500')}>
                        {s.shift_end ? when(s.shift_end) : <span className="font-semibold text-emerald-600">{t('Open')}</span>}
                      </td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right')}>{each((d) => formatMoney(d.expected, d.currency))}</td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right')}>
                        {each((d) => (d.counted === null ? '—' : formatMoney(d.counted, d.currency)))}
                      </td>
                      <td className={clsx(tdClass, 'whitespace-nowrap text-right')}>
                        {each((d) => (d.difference === null ? '—' : <Difference value={Number(d.difference)} currency={d.currency} />))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </TableCard>
        {pages > 1 && (
          <div className="flex items-center justify-end gap-3 text-sm text-slate-500">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)} className={btnSecondary}>{t('Newer')}</button>
            {t('Page {page} of {total}', { page, total: pages })}
            <button disabled={page >= pages} onClick={() => setPage(page + 1)} className={btnSecondary}>{t('Older')}</button>
          </div>
        )}
      </div>

      <SlideOver open={panel === 'open'} onClose={closePanel} icon={CalculatorIcon} title={t('Open Shift')}
        subtitle={t('Count the cash in the drawer first')} onSubmit={submit}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Open Shift')} />}>
        {errorBox}
        <FormSection title={t('Cash at the Start')}>
          {currencies.map((c, i) => amountField(c, t('Cash in {currency}', { currency: c }), i === 0))}
        </FormSection>
        <FormSection title={t('Note')}>{notesField(t('Note (optional)'), false)}</FormSection>
      </SlideOver>

      <SlideOver open={panel === 'close' && !!closing} onClose={closePanel} icon={CalculatorIcon} title={t('Count and Close')}
        subtitle={closing ? `${closing.user_name} · ${t('since {date}', { date: when(closing.shift_start) })}` : undefined} onSubmit={submit}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={t('Close Shift')} />}>
        {errorBox}
        <p className="text-sm text-slate-600">{t('Count the cash in the drawer and enter each currency on its own. A closed shift cannot be changed.')}</p>
        <FormSection title={t('Cash Counted')}>
          {closing?.cash.map((d, i) => (
            <div key={d.currency}>
              {amountField(d.currency, t('Cash in {currency}', { currency: d.currency }), i === 0 || Number(d.expected) !== 0)}
              <p className="mt-1 flex flex-wrap justify-between gap-x-3 text-xs text-slate-500">
                <span>{t('Must be there: {amount}', { amount: formatMoney(d.expected, d.currency) })}</span>
                {amounts[d.currency] && <Difference value={Number(amounts[d.currency]) - Number(d.expected)} currency={d.currency} />}
              </p>
            </div>
          ))}
        </FormSection>
        <FormSection title={t('Note')}>{notesField(off ? t('What explains the difference?') : t('Note (optional)'), off)}</FormSection>
      </SlideOver>

      <SlideOver open={!!viewing} onClose={closeView} icon={CalculatorIcon} title={viewing?.shift.user_name || t('Cashier')}
        subtitle={viewing ? `${when(viewing.shift.shift_start)} – ${viewing.shift.shift_end ? when(viewing.shift.shift_end) : t('open')}` : undefined}
        footer={viewing && mayClose(viewing.shift) && (
          <button onClick={() => startClose(viewing.shift.id)} className={btnPrimary}>{t('Count and Close')}</button>
        )}>
        {viewing && <>
          <DrawerCards rows={viewing.shift.cash} stacked />
          <DetailSection title={t('Not in the Drawer')} rows={[
            [t('Mobile money'), formatMoney(viewing.shift.total_mobile_received)],
            [t('Cards'), formatMoney(viewing.shift.total_card_received)],
          ]} />
          {viewing.methods && viewing.methods.length > 0 && (
            <DetailSection title={t('Payments by Method')}
              rows={viewing.methods.map((m): [string, string] => [`${t(m.label)} (${m.count})`, formatMoney(m.amount)])} />
          )}
          {viewing.shift.notes && (
            <section>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Note')}</p>
              <p className="whitespace-pre-line text-sm text-slate-700">{viewing.shift.notes}</p>
            </section>
          )}
        </>}
      </SlideOver>
    </Layout>
  );
}
