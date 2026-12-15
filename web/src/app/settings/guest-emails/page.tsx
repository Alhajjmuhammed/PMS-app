'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { format } from 'date-fns';
import { EnvelopeIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { hotelTime } from '@/lib/dates';
import { apiErrorMessage } from '@/lib/apiErrors';
import {
  emailStatusClass, GuestEmail, guestEmailService, GuestEmailSettings, GuestEmailSwitch,
} from '@/lib/guestEmails';
import {
  PageHeader, FormSection, TableCard, EmptyState, LoadingState, Toast, btnSecondary,
  thClass, stackCell, stackHead, stackRow, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';

const SWITCHES: { key: GuestEmailSwitch; title: string; text: string }[] = [
  { key: 'on_confirmed', title: 'Booking confirmed', text: 'When a booking is confirmed, the guest gets the dates, rooms and price.' },
  { key: 'on_changed', title: 'Booking changed', text: 'When the dates or rooms of a confirmed booking change.' },
  { key: 'on_cancelled', title: 'Booking cancelled', text: 'When a confirmed booking is cancelled.' },
  { key: 'reminder', title: 'Reminder before arrival', text: 'In the morning of the day before arrival.' },
  { key: 'channel_guests', title: 'Guests from booking sites', text: 'Also send these emails for bookings that came in from a booking site, when it gave an address.' },
];

export default function GuestEmailsPage() {
  const { can } = useAuth();
  const canEdit = can('property.settings');
  const canSeeLog = can('notifications.logs');
  const [settings, setSettings] = useState<GuestEmailSettings | null>(null);
  const [saving, setSaving] = useState<GuestEmailSwitch | null>(null);
  const [problem, setProblem] = useState('');
  const [log, setLog] = useState<GuestEmail[]>([]);
  const [page, setPage] = useState(1);
  const [more, setMore] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const show = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const loadLog = useCallback(async (wanted: number) => {
    try {
      const r = await guestEmailService.log(wanted);
      setLog(r.results);
      setMore(!!r.next);
      setPage(wanted);
    } catch (err) {
      setToast({ msg: apiErrorMessage(err, 'The list of emails cannot be loaded.'), ok: false });
    }
  }, []);

  useEffect(() => {
    guestEmailService.settings().then(setSettings).catch((err) => setProblem(apiErrorMessage(err, 'The settings cannot be loaded.')));
    if (canSeeLog) loadLog(1);
  }, [canSeeLog, loadLog]);

  const change = async (key: GuestEmailSwitch, value: boolean) => {
    setSaving(key);
    try {
      setSettings(await guestEmailService.saveSettings({ [key]: value }));
      show('Saved');
    } catch (err) {
      show(apiErrorMessage(err, 'Not saved'), false);
    } finally {
      setSaving(null);
    }
  };

  return (
    <Layout>
      <div className="space-y-5 p-5 lg:p-6">
        <Toast toast={toast} />
        <PageHeader icon={EnvelopeIcon} title="Emails to Guests" subtitle="Which emails guests get about their booking"
          crumbs={[{ label: 'Settings', href: '/settings' }]}
          actions={can('notifications.templates')
            ? <Link href="/settings/email-templates" className={btnSecondary}>Change the text</Link> : undefined} />

        {problem && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{problem}</div>}
        {!settings && !problem && <LoadingState />}
        {settings && !settings.email_ready && (
          <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
            <strong>No email goes out at the moment.</strong> {settings.email_problem}
          </div>
        )}
        {settings && (
          <div className="rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
            <FormSection title="Send an email for">
              {SWITCHES.map(({ key, title, text }) => (
                <label key={key} className="flex cursor-pointer items-center justify-between gap-4 rounded-xl bg-slate-50 px-4 py-3">
                  <span>
                    <span className="text-sm font-semibold text-slate-700">{title}</span>
                    <span className="block text-xs text-slate-500">{text}</span>
                  </span>
                  <input type="checkbox" checked={settings[key]} disabled={!canEdit || saving !== null}
                    onChange={(e) => change(key, e.target.checked)}
                    className="h-5 w-5 flex-shrink-0 rounded border-gray-300 text-brand-600 focus:ring-brand-500 disabled:opacity-50" />
                </label>
              ))}
            </FormSection>
            <p className="mt-4 text-xs text-slate-500">
              {settings.reply_to
                ? <>When a guest answers an email, the answer goes to <strong>{settings.reply_to}</strong> (the email of the property).</>
                : 'The property has no email address yet, so guests cannot answer these emails. Add one in the property details.'}
            </p>
          </div>
        )}

        {canSeeLog && (
          <TableCard>
            <table className="w-full text-sm">
              <thead className={stackHead}>
                <tr className={theadRowClass}>
                  <th className={thClass}>Date</th>
                  <th className={thClass}>Email</th>
                  <th className={thClass}>To</th>
                  <th className={thClass}>Result</th>
                  <th className={thClass} />
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {log.map((e) => (
                  <tr key={e.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} whitespace-nowrap text-xs text-slate-600`}>{format(hotelTime(e.sent_at || e.created_at), 'dd MMM yyyy, HH:mm')}</td>
                    <td className={`${tdClass} ${stackCell}`}>{e.kind_display || 'Email'}</td>
                    <td className={`${tdClass} ${stackCell} break-words text-xs text-slate-600`}>{e.to_email || '—'}</td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${emailStatusClass(e.status)}`}>{e.status_display}</span>
                      {e.error_message && <p className="mt-1 max-w-md text-xs text-slate-500">{e.error_message}</p>}
                    </td>
                    <td className={`${tdClass} ${stackCell} text-right`}>
                      {e.related_object_id && can('reservations.view') && (
                        <Link href={`/reservations/${e.related_object_id}`} className="whitespace-nowrap text-xs font-semibold text-brand-600 hover:text-brand-700">Open booking</Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {log.length === 0 && <EmptyState icon={EnvelopeIcon} title="No emails to guests yet" />}
            {(page > 1 || more) && (
              <div className="flex justify-end gap-2 border-t border-slate-100 px-4 py-3">
                <button type="button" className={btnSecondary} disabled={page === 1} onClick={() => loadLog(page - 1)}>Newer</button>
                <button type="button" className={btnSecondary} disabled={!more} onClick={() => loadLog(page + 1)}>Older</button>
              </div>
            )}
          </TableCard>
        )}
      </div>
    </Layout>
  );
}
