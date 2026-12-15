'use client';

import { useState, useEffect } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { AdjustmentsHorizontalIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, Toast, btnPrimary, btnSecondary, labelClass, inputClass } from '@/components/ui';
import { t } from '@/lib/i18n';
import LanguageSelect from '@/components/LanguageSelect';

const STORAGE_KEY = 'pms_user_preferences';

const defaultPreferences: Preferences = {
  dateFormat: 'MM/DD/YYYY',
  theme: 'light',
  itemsPerPage: 20,
  emailDigest: 'daily',
  autoSaveInterval: 5,
};

interface Preferences {
  dateFormat: string;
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
      setMessage({ text: t('Preferences saved on this device.'), ok: true });
      setTimeout(() => setMessage(null), 3500);
    } catch (error) {
      console.error('Failed to save preferences:', error);
      setMessage({ text: t('Failed to save preferences'), ok: false });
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
          title={t('User Preferences')}
          subtitle={t('Customize your application experience - this browser only')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={<>
            <button onClick={() => setPreferences(defaultPreferences)} className={btnSecondary}>
              {t('Reset to Defaults')}
            </button>
            <button onClick={handleSave} disabled={loading} className={btnPrimary}>
              {loading ? t('Saving...') : t('Save Preferences')}
            </button>
          </>}
        />

        <div className={cardClass}>
          <FormSection title={t('Language')}>
            <div className="max-w-sm">
              <label className={labelClass} htmlFor="language">{t('Language')}</label>
              <LanguageSelect id="language" />
              <p className="mt-1 text-xs text-slate-500">{t('Saved on your account at once, for every device you sign in on.')}</p>
            </div>
          </FormSection>
        </div>

        <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          <strong>{t('Saved in this browser only - not shared with other devices or staff.')}</strong>{' '}{t('This applies to the options below.')}
        </div>

        {/* Dates */}
        <div className={cardClass}>
          <FormSection title={t('Date Format')}>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>{t('Date Format')}</label>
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
            </div>
          </FormSection>
        </div>

        {/* Display Settings */}
        <div className={cardClass}>
          <FormSection title={t('Display Settings')}>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className={labelClass}>{t('Theme')}</label>
                <select
                  className={inputClass}
                  value={preferences.theme}
                  onChange={(e) => setPreferences({ ...preferences, theme: e.target.value })}
                >
                  <option value="light">{t('Light')}</option>
                  <option value="dark">{t('Dark')}</option>
                  <option value="auto">{t('Auto (System)')}</option>
                </select>
              </div>

              <div>
                <label className={labelClass}>{t('Items Per Page')}</label>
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

        {/* Workflow Settings */}
        <div className={cardClass}>
          <FormSection title={t('Workflow Settings')}>
            <div>
              <label className={labelClass}>
                {t('Auto-save Interval (minutes)')}
              </label>
              <select
                className={inputClass}
                value={preferences.autoSaveInterval}
                onChange={(e) => setPreferences({ ...preferences, autoSaveInterval: parseInt(e.target.value) })}
              >
                <option value="0">{t('Disabled')}</option>
                <option value="1">{t('1 minute')}</option>
                <option value="5">{t('5 minutes')}</option>
                <option value="10">{t('10 minutes')}</option>
                <option value="15">{t('15 minutes')}</option>
              </select>
              <p className="text-xs text-slate-500 mt-1">{t('Automatically save form drafts')}</p>
            </div>

            <div className="flex items-center">
              <input
                type="checkbox"
                id="confirmActions"
                className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
              />
              <label htmlFor="confirmActions" className="ml-2 block text-sm text-gray-700">
                {t('Confirm before deleting items')}
              </label>
            </div>

            <div className="flex items-center">
              <input
                type="checkbox"
                id="compactView"
                className="h-4 w-4 text-brand-600 focus:ring-brand-500 border-gray-300 rounded"
              />
              <label htmlFor="compactView" className="ml-2 block text-sm text-gray-700">
                {t('Use compact table view')}
              </label>
            </div>
          </FormSection>
        </div>

        {/* Actions */}
        <div className="flex gap-3">
          <button onClick={handleSave} disabled={loading} className={btnPrimary}>
            {loading ? t('Saving...') : t('Save Preferences')}
          </button>
          <button onClick={() => setPreferences(defaultPreferences)} className={btnSecondary}>
            {t('Reset to Defaults')}
          </button>
        </div>
      </div>
    </Layout>
  );
}
