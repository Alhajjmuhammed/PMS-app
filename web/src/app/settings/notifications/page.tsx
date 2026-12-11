'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { BellIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, Toast, btnPrimary } from '@/components/ui';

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
      {loading ? 'Saving…' : 'Save Settings'}
    </button>
  );

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={saved ? { msg: 'Notification settings saved on this device.', ok: true } : null} />

        <PageHeader
          icon={BellIcon}
          title="Notification Settings"
          subtitle="Choose how and when you are notified"
          crumbs={[{ label: 'Settings', href: '/settings' }]}
          actions={saveButton}
        />

        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>Saved on this device only.</strong> These settings are stored in this browser only. They do not change which notifications the server sends and are not shared with your other devices.
        </div>

        <div className={cardClass}>
          <FormSection title="Email Notifications">
            {row('email_reservations', 'New Reservations', 'Receive emails when new reservations are created')}
            {row('email_checkins', 'Check-ins', 'Notifications for guest check-ins')}
            {row('email_checkouts', 'Check-outs', 'Notifications for guest check-outs')}
            {row('email_maintenance', 'Maintenance Requests', 'Alerts for new maintenance requests')}
            {row('email_reports', 'Daily Reports', 'Receive daily summary reports')}
          </FormSection>
        </div>

        <div className={cardClass}>
          <FormSection title="Push Notifications">
            {row('push_reservations', 'New Reservations', 'Push notifications for new bookings')}
            {row('push_checkins', 'Check-ins', 'Real-time check-in notifications')}
            {row('push_checkouts', 'Check-outs', 'Real-time check-out notifications')}
            {row('push_maintenance', 'Maintenance', 'Urgent maintenance alerts')}
            {row('push_housekeeping', 'Housekeeping', 'Housekeeping task updates')}
          </FormSection>
        </div>

        <div className={cardClass}>
          <FormSection title="SMS Notifications">
            {row('sms_enabled', 'Enable SMS', 'Receive SMS notifications')}
            {settings.sms_enabled && row('sms_critical_only', 'Critical Only', 'Only send SMS for critical alerts')}
          </FormSection>
        </div>

        <div className="flex justify-end">{saveButton}</div>
      </div>
    </Layout>
  );
}
