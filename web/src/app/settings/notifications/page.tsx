'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { BellIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, LoadingState, Toast } from '@/components/ui';
import { t } from '@/lib/i18n';

const URL = '/api/v1/notifications/preferences/';

interface Kind {
  kind: string;
  name: string;
  description: string;
  on: boolean;
}

interface Preferences {
  /** Can the server send to phones at all? */
  push_ready: boolean;
  /** Phones this person is signed in on with the app. */
  phones: number;
  kinds: Kind[];
}

/** The signed-in person's own choices, kept on the server (web and phone). */
export default function NotificationsSettingsPage() {
  const [data, setData] = useState<Preferences | null>(null);
  const [problem, setProblem] = useState('');
  const [saving, setSaving] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  useEffect(() => {
    api.get<Preferences>(URL).then((r) => setData(r.data))
      .catch((err) => setProblem(apiErrorMessage(err, t('Your choices cannot be loaded.'))));
  }, []);

  const change = async (kind: string, on: boolean) => {
    setSaving(kind);
    try {
      setData((await api.patch<Preferences>(URL, { kinds: { [kind]: on } })).data);
      setToast({ msg: t('Saved'), ok: true });
    } catch (err) {
      setToast({ msg: apiErrorMessage(err, t('Not saved')), ok: false });
    } finally {
      setSaving('');
      setTimeout(() => setToast(null), 3500);
    }
  };

  const phoneText = !data ? '' : !data.push_ready
    ? t('Notifications on phones are switched off on this server. You see them here on the web (the bell at the top) and in the list in the app.')
    : data.phones
      ? t('You get these under the bell at the top, and on the phone where you are signed in to the app.')
      : t('You get these under the bell at the top. To get them on your phone too, sign in to the app there and allow notifications.');

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />
        <PageHeader icon={BellIcon} title={t('Notification Preferences')} subtitle={t('What you want to be told about')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]} />

        {problem && <div role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{problem}</div>}
        {!data && !problem && <LoadingState />}
        {data && (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
            <FormSection title={t('Tell me about')}>
              {data.kinds.length === 0 && <p className="text-sm text-slate-500">{t('There are no notifications for your work at the moment.')}</p>}
              {data.kinds.map((k) => (
                <label key={k.kind} className="flex items-center justify-between gap-4 bg-slate-50 rounded-xl px-4 py-3 cursor-pointer">
                  <span>
                    <span className="text-sm font-semibold text-slate-700">{t(k.name)}</span>
                    <span className="block text-xs text-slate-500">{t(k.description)}</span>
                  </span>
                  <input type="checkbox" checked={k.on} disabled={saving !== ''} onChange={(e) => change(k.kind, e.target.checked)}
                    className="rounded border-gray-300 text-brand-600 focus:ring-brand-500 h-5 w-5 flex-shrink-0 disabled:opacity-50" />
                </label>
              ))}
            </FormSection>
            <p className="mt-4 text-xs text-slate-500">{phoneText}</p>
          </div>
        )}
      </div>
    </Layout>
  );
}
