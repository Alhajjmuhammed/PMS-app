'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { AdjustmentsHorizontalIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, Toast, btnPrimary, btnSecondary, labelClass, inputClass } from '@/components/ui';

const STORAGE_KEY = 'pms_user_preferences';

const defaultPreferences: Preferences = {
  language: 'en',
  timezone: 'UTC',
  dateFormat: 'MM/DD/YYYY',
  currency: 'USD',
  theme: 'light',
  itemsPerPage: 20,
  emailDigest: 'daily',
  autoSaveInterval: 5,
};

interface Preferences {
  language: string;
  timezone: string;
  dateFormat: string;
  currency: string;
  theme: string;
  itemsPerPage: number;
  emailDigest: string;
  autoSaveInterval: number;
}

const cardClass = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-6';

export default function PreferencesPage() {
  const { user } = useAuth();
  const [loading, setLoading] = useState(false);
  const [preferences, setPreferences] = useState<Preferences>(defaultPreferences);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);

  useEffect(() => {
    const key = `${STORAGE_KEY}_${user?.id ?? 'anon'}`;
    const saved = localStorage.getItem(key);
    if (saved) {
      try { setPreferences({ ...defaultPreferences, ...JSON.parse(saved) }); } catch {}
    }
  }, [user?.id]);

  const handleSave = async () => {
    setLoading(true);
    try {
      const key = `${STORAGE_KEY}_${user?.id ?? 'anon'}`;
      localStorage.setItem(key, JSON.stringify(preferences));
      setMessage({ text: 'Preferences saved on this device.', ok: true });
      setTimeout(() => setMessage(null), 3500);
    } catch (error) {
      console.error('Failed to save preferences:', error);
      setMessage({ text: 'Failed to save preferences', ok: false });
      setTimeout(() => setMessage(null), 3500);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={message && { msg: message.text, ok: message.ok }} />

        <PageHeader
          icon={AdjustmentsHorizontalIcon}
          title="User Preferences"
          subtitle="Customize your application experience"
          crumbs={[{ label: 'Settings', href: '/settings' }]}
          actions={<>
            <button onClick={() => setPreferences(defaultPreferences)} className={btnSecondary}>
              Reset to Defaults
            </button>
            <button onClick={handleSave} disabled={loading} className={btnPrimary}>
              {loading ? 'Saving...' : 'Save Preferences'}
            </button>
          </>}
        />

        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>Saved on this device only.</strong> These preferences are stored in this browser only and are not shared with your other devices.
        </div>

        {/* Localization */}
        <div className={cardClass}>
          <FormSection title="Localization">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>Language</label>
                <select
                  className={inputClass}
                  value={preferences.language}
                  onChange={(e) => setPreferences({ ...preferences, language: e.target.value })}
                >
                  <option value="en">English</option>
                  <option value="es">Spanish</option>
                  <option value="fr">French</option>
                  <option value="de">German</option>
                  <option value="ar">Arabic</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>Timezone</label>
                <select
                  className={inputClass}
                  value={preferences.timezone}
                  onChange={(e) => setPreferences({ ...preferences, timezone: e.target.value })}
                >
                  <option value="UTC">UTC</option>
                  <option value="America/New_York">Eastern Time (ET)</option>
                  <option value="America/Chicago">Central Time (CT)</option>
                  <option value="America/Denver">Mountain Time (MT)</option>
                  <option value="America/Los_Angeles">Pacific Time (PT)</option>
                  <option value="Europe/London">London (GMT)</option>
                  <option value="Europe/Paris">Paris (CET)</option>
                  <option value="Asia/Dubai">Dubai (GST)</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>Date Format</label>
                <select
                  className={inputClass}
                  value={preferences.dateFormat}
                  onChange={(e) => setPreferences({ ...preferences, dateFormat: e.target.value })}
                >
                  <option value="MM/DD/YYYY">MM/DD/YYYY (US)</option>
                  <option value="DD/MM/YYYY">DD/MM/YYYY (UK/EU)</option>
                  <option value="YYYY-MM-DD">YYYY-MM-DD (ISO)</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>Currency</label>
                <select
                  className={inputClass}
                  value={preferences.currency}
                  onChange={(e) => setPreferences({ ...preferences, currency: e.target.value })}
                >
                  <option value="USD">USD - US Dollar</option>
                  <option value="EUR">EUR - Euro</option>
                  <option value="GBP">GBP - British Pound</option>
                  <option value="AED">AED - UAE Dirham</option>
                  <option value="JPY">JPY - Japanese Yen</option>
                  <option value="AUD">AUD - Australian Dollar</option>
                </select>
              </div>
            </div>
          </FormSection>
        </div>

        {/* Display Settings */}
        <div className={cardClass}>
          <FormSection title="Display Settings">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>Theme</label>
                <select
                  className={inputClass}
                  value={preferences.theme}
                  onChange={(e) => setPreferences({ ...preferences, theme: e.target.value })}
                >
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                  <option value="auto">Auto (System)</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>Items Per Page</label>
                <input
                  type="number"
                  min="10"
                  max="100"
                  step="10"
                  className={inputClass}
                  value={preferences.itemsPerPage}
                  onChange={(e) => setPreferences({ ...preferences, itemsPerPage: parseInt(e.target.value) })}
                />
              </div>
            </div>
          </FormSection>
        </div>

        {/* Email Settings */}
        <div className={cardClass}>
          <FormSection title="Email Settings">
            <div>
              <label className={labelClass}>Email Digest Frequency</label>
              <select
                className={inputClass}
                value={preferences.emailDigest}
                onChange={(e) => setPreferences({ ...preferences, emailDigest: e.target.value })}
              >
                <option value="never">Never</option>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </select>
              <p className="text-xs text-slate-500 mt-1">Receive summary emails of your activity</p>
            </div>
          </FormSection>
        </div>

        {/* Workflow Settings */}
        <div className={cardClass}>
          <FormSection title="Workflow Settings">
            <div>
              <label className={labelClass}>
                Auto-save Interval (minutes)
              </label>
              <select
                className={inputClass}
                value={preferences.autoSaveInterval}
                onChange={(e) => setPreferences({ ...preferences, autoSaveInterval: parseInt(e.target.value) })}
              >
                <option value="0">Disabled</option>
                <option value="1">1 minute</option>
                <option value="5">5 minutes</option>
                <option value="10">10 minutes</option>
                <option value="15">15 minutes</option>
              </select>
              <p className="text-xs text-slate-500 mt-1">Automatically save form drafts</p>
            </div>

            <div className="flex items-center">
              <input
                type="checkbox"
                id="confirmActions"
                className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
              />
              <label htmlFor="confirmActions" className="ml-2 block text-sm text-gray-700">
                Confirm before deleting items
              </label>
            </div>

            <div className="flex items-center">
              <input
                type="checkbox"
                id="compactView"
                className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
              />
              <label htmlFor="compactView" className="ml-2 block text-sm text-gray-700">
                Use compact table view
              </label>
            </div>
          </FormSection>
        </div>

        {/* Actions */}
        <div className="flex gap-3">
          <button onClick={handleSave} disabled={loading} className={btnPrimary}>
            {loading ? 'Saving...' : 'Save Preferences'}
          </button>
          <button onClick={() => setPreferences(defaultPreferences)} className={btnSecondary}>
            Reset to Defaults
          </button>
        </div>
      </div>
    </Layout>
  );
}
