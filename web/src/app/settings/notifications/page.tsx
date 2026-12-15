'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { BellIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, Toast, btnPrimary } from '@/components/ui';
import { t } from '@/lib/i18n';

const STORAGE_KEY = 'pms_notification_settings';

const defaultSettings = {
  email_reservations: true,
  email_checkins: true,
  email_checkouts: false,
  email_maintenance: true,
  email_reports: true,
  push_reservations: true,
  push_checkins: true,
  push_checkouts: false,
  push_maintenance: true,
  push_housekeeping: false,
  sms_enabled: false,
  sms_critical_only: true,
};

type SettingKey = keyof typeof defaultSettings;

const cardClass = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-6';

function ToggleRow({ title, text, checked, onChange }: { title: string; text: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center justify-between gap-4 bg-slate-50 rounded-xl px-4 py-3 cursor-pointer">
      <div>
        <span className="text-sm font-semibold text-slate-700">{title}</span>
        <p className="text-xs text-slate-500">{text}</p>
      </div>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="rounded border-gray-300 text-brand-600 focus:ring-brand-500 h-5 w-5"
      />
    </label>
  );
}

export default function NotificationsSettingsPage() {
  const { user } = useAuth();
  const [loading, setLoading] = useState(false);
  const [settings, setSettings] = useState(defaultSettings);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const key = `${STORAGE_KEY}_${user?.id ?? 'anon'}`;
    const saved = localStorage.getItem(key);
    if (saved) {
      try { setSettings({ ...defaultSettings, ...JSON.parse(saved) }); } catch {}
    }
  }, [user?.id]);

  const handleSave = async () => {
    setLoading(true);
    try {
      const key = `${STORAGE_KEY}_${user?.id ?? 'anon'}`;
      localStorage.setItem(key, JSON.stringify(settings));
      setSaved(true);
      setTimeout(() => setSaved(false), 3500);
    } finally {
      setLoading(false);
    }
  };

  const row = (key: SettingKey, title: string, text: string) => (
    <ToggleRow
      key={key}
      title={title}
      text={text}
      checked={settings[key]}
      onChange={(v) => setSettings({ ...settings, [key]: v })}
    />
  );

  const saveButton = (
    <button onClick={handleSave} disabled={loading} className={btnPrimary}>
      {loading ? t('Saving…') : t('Save Settings')}
    </button>
  );

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={saved ? { msg: t('Notification settings saved on this device.'), ok: true } : null} />

        <PageHeader
          icon={BellIcon}
          title={t('Notification Settings')}
          subtitle={t('Which notifications you want to see - this browser only')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={saveButton}
        />

        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>{t('Saved in this browser only - not shared with other devices or staff.')}</strong>{' '}{t('These choices do not change which emails, SMS or push notifications the server sends.')}
        </div>

        <div className={cardClass}>
          <FormSection title={t('Email Notifications')}>
            {row('email_reservations', t('New Reservations'), t('Receive emails when new reservations are created'))}
            {row('email_checkins', t('Check-ins'), t('Notifications for guest check-ins'))}
            {row('email_checkouts', t('Check-outs'), t('Notifications for guest check-outs'))}
            {row('email_maintenance', t('Maintenance Requests'), t('Alerts for new maintenance requests'))}
            {row('email_reports', t('Daily Reports'), t('Receive daily summary reports'))}
          </FormSection>
        </div>

        <div className={cardClass}>
          <FormSection title={t('Push Notifications')}>
            {row('push_reservations', t('New Reservations'), t('Push notifications for new bookings'))}
            {row('push_checkins', t('Check-ins'), t('Real-time check-in notifications'))}
            {row('push_checkouts', t('Check-outs'), t('Real-time check-out notifications'))}
            {row('push_maintenance', t('Maintenance'), t('Urgent maintenance alerts'))}
            {row('push_housekeeping', t('Housekeeping'), t('Housekeeping task updates'))}
          </FormSection>
        </div>

        <div className={cardClass}>
          <FormSection title={t('SMS Notifications')}>
            {row('sms_enabled', t('Enable SMS'), t('Receive SMS notifications'))}
            {settings.sms_enabled && row('sms_critical_only', t('Critical Only'), t('Only send SMS for critical alerts'))}
          </FormSection>
        </div>

        <div className="flex justify-end">{saveButton}</div>
      </div>
    </Layout>
  );
}
