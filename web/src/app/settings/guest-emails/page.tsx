'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { EnvelopeIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { hotelTime, showDate } from '@/lib/dates';
import { apiErrorMessage } from '@/lib/apiErrors';
import {
  emailStatusClass, GuestEmail, guestEmailService, GuestEmailSettings, GuestEmailSwitch,
} from '@/lib/guestEmails';
import {
  inputClass, labelClass, PageHeader, FormSection, TableCard, EmptyState, LoadingState, Toast, btnSecondary,
  thClass, stackCell, stackHead, stackRow, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import { LANGUAGES, msg, t, tServer } from '@/lib/i18n';
import { useLatest } from '@/lib/useLatest';
import { tNodes } from '@/lib/i18nNodes';

const SWITCHES: { key: GuestEmailSwitch; title: string; text: string }[] = [
  { key: 'on_confirmed', title: msg('Booking confirmed'), text: msg('When a booking is confirmed, the guest gets the dates, rooms and price.') },
  { key: 'on_changed', title: msg('Booking changed'), text: msg('When the dates or rooms of a confirmed booking change.') },
  { key: 'on_cancelled', title: msg('Booking cancelled'), text: msg('When a confirmed booking is cancelled.') },
  { key: 'reminder', title: msg('Reminder before arrival'), text: msg('In the morning of the day before arrival.') },
  { key: 'channel_guests', title: msg('Guests from booking sites'), text: msg('Also send these emails for bookings that came in from a booking site, when it gave an address.') },
];

export default function GuestEmailsPage() {
  const { can } = useAuth();
  const canEdit = can('property.settings');
  const canSeeLog = can('notifications.logs');
  const [settings, setSettings] = useState<GuestEmailSettings | null>(null);
  const [saving, setSaving] = useState<GuestEmailSwitch | 'language' | null>(null);
  const [problem, setProblem] = useState('');
  const [log, setLog] = useState<GuestEmail[]>([]);
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const show = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const asking = useLatest();
  const loadLog = useCallback(async (wanted: number) => {
    const current = asking();
    try {
      const r = await guestEmailService.log(wanted);
      if (!current()) return;
      setLog(r.results);
      setMore(!!r.next);
      setPage(wanted);
    } catch (err) {
      setToast({ msg: apiErrorMessage(err, t('The list of emails cannot be loaded.')), ok: false });
    }
  }, [asking]);

  useEffect(() => {
    guestEmailService.settings().then(setSettings).catch((err) => setProblem(apiErrorMessage(err, t('The settings cannot be loaded.'))));
    if (canSeeLog) loadLog(1);
  }, [canSeeLog, loadLog]);

  const change = async (key: GuestEmailSwitch | 'language', value: boolean | string) => {
    setSaving(key);
    try {
      setSettings(await guestEmailService.saveSettings({ [key]: value }));
      show(t('Saved'));
    } catch (err) {
      show(apiErrorMessage(err, t('Not saved')), false);
    } finally {
      setSaving(null);
    }
  };

  return (
    <Layout>
      <div className="space-y-5 p-5 lg:p-6">
        <Toast toast={toast} />
        <PageHeader icon={EnvelopeIcon} title={t('Emails to Guests')} subtitle={t('Which emails guests get about their booking')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={can('notifications.templates')
            ? <Link href="/settings/email-templates" className={btnSecondary}>{t('Change the text')}</Link> : undefined} />

        {problem && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{problem}</div>}
        {!settings && !problem && <LoadingState />}
        {settings && !settings.email_ready && (
          <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            <strong>{t('No email goes out at the moment.')}</strong> {tServer(settings.email_problem)}
          </div>
        )}
        {settings && (
          <div className="rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
            <FormSection title={t('Send an email for')}>
              {SWITCHES.map(({ key, title, text }) => (
                <label key={key} className="flex cursor-pointer items-center justify-between gap-4 rounded-xl bg-slate-50 px-4 py-3">
                  <span>
                    <span className="text-sm font-semibold text-slate-700">{t(title)}</span>
                    <span className="block text-xs text-slate-500">{t(text)}</span>
                  </span>
                  <input type="checkbox" checked={settings[key]} disabled={!canEdit || saving !== null}
                    onChange={(e) => change(key, e.target.checked)}
                    className="h-5 w-5 flex-shrink-0 rounded border-gray-300 text-brand-600 focus:ring-brand-500 disabled:opacity-50" />
                </label>
              ))}
            </FormSection>
            <div className="mt-5">
              <label className={labelClass} htmlFor="email-language">{t('Language of the emails')}</label>
              <select id="email-language" value={settings.language} disabled={!canEdit || saving !== null}
                onChange={(e) => change('language', e.target.value as GuestEmailSettings['language'])} className={inputClass}>
                {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
              </select>
              <p className="mt-1 text-xs text-slate-500">{t('For guests without a language of their own in the guest details.')}</p>
            </div>
            <p className="mt-4 text-xs text-slate-500">
              {settings.reply_to
                ? tNodes('When a guest answers an email, the answer goes to {address} (the email of the property).', { address: <strong>{settings.reply_to}</strong> })
                : t('The property has no email address yet, so guests cannot answer these emails. Add one in the property details.')}
            </p>
          </div>
        )}

        {canSeeLog && (
          <TableCard>
            <table className="w-full text-sm">
              <thead className={stackHead}>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Date')}</th>
                  <th className={thClass}>{t('Email')}</th>
                  <th className={thClass}>{t('To')}</th>
                  <th className={thClass}>{t('Result')}</th>
                  <th className={thClass} />
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {log.map((e) => (
                  <tr key={e.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} whitespace-nowrap text-xs text-slate-600`}>{showDate(hotelTime(e.sent_at || e.created_at), true)}</td>
                    <td className={`${tdClass} ${stackCell}`}>{t(e.kind_display || 'Email')}</td>
                    <td className={`${tdClass} ${stackCell} break-words text-xs text-slate-600`}>{e.to_email || '—'}</td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${emailStatusClass(e.status)}`}>{t(e.status_display)}</span>
                      {e.error_message && <p className="mt-1 max-w-md text-xs text-slate-500">{tServer(e.error_message)}</p>}
                    </td>
                    <td className={`${tdClass} ${stackCell} text-right`}>
                      {e.related_object_id && can('reservations.view') && (
                        <Link href={`/reservations/${e.related_object_type === 'booking' ? 'bookings/' : ''}${e.related_object_id}`} className="whitespace-nowrap text-xs font-semibold text-brand-600 hover:text-brand-700">{t('Open booking')}</Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {log.length === 0 && <EmptyState icon={EnvelopeIcon} title={t('No emails to guests yet')} />}
            {(page > 1 || more) && (
              <div className="flex justify-end gap-2 border-t border-slate-100 px-4 py-3">
                <button type="button" className={btnSecondary} disabled={page === 1} onClick={() => loadLog(page - 1)}>{t('Newer')}</button>
                <button type="button" className={btnSecondary} disabled={!more} onClick={() => loadLog(page + 1)}>{t('Older')}</button>
              </div>
            )}
          </TableCard>
        )}
      </div>
    </Layout>
  );
}
