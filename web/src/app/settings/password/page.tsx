'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { KeyIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import { PageHeader, FormSection, Toast, btnPrimary, btnSecondary, labelClass, inputClass } from '@/components/ui';
import { t } from '@/lib/i18n';

export default function PasswordChangePage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [formData, setFormData] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (formData.new_password !== formData.confirm_password) {
      setMessage({ text: t('New passwords do not match'), ok: false });
      return;
    }

    if (formData.new_password.length < 8) {
      setMessage({ text: t('Password must be at least 8 characters long'), ok: false });
      return;
    }

    try {
      setLoading(true);
      await api.post('/api/v1/auth/change-password/', {
        old_password: formData.current_password,
        new_password: formData.new_password,
        confirm_password: formData.confirm_password,
      });
      setMessage({ text: t('Password changed successfully!'), ok: true });
      setFormData({ current_password: '', new_password: '', confirm_password: '' });
      setTimeout(() => router.push('/settings'), 1000);
    } catch (error: any) {
      setMessage({ text: apiErrorMessage(error, t('Failed to change password')), ok: false });
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={message && { msg: message.text, ok: message.ok }} />

        <PageHeader
          icon={KeyIcon}
          title={t('Change Password')}
          subtitle={t('Update the password you use to sign in')}
          crumbs={[{ label: t('Settings'), href: '/settings' }]}
          actions={
            <button onClick={() => router.push('/settings')} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" />{' '}{t('Back to Settings')}
            </button>
          }
        />

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
          <form onSubmit={handleSubmit} className="lg:col-span-2 bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-5">
            <FormSection title={t('Password')}>
              <div>
                <label className={labelClass}>{t('Current Password *')}</label>
                <input
                  type="password"
                  value={formData.current_password}
                  onChange={(e) => setFormData({ ...formData, current_password: e.target.value })}
                  className={inputClass}
                  required
                />
              </div>
              <div>
                <label className={labelClass}>{t('New Password *')}</label>
                <input
                  type="password"
                  value={formData.new_password}
                  onChange={(e) => setFormData({ ...formData, new_password: e.target.value })}
                  className={inputClass}
                  required
                />
                <p className="mt-1 text-xs text-slate-500">{t('Must be at least 8 characters long')}</p>
              </div>
              <div>
                <label className={labelClass}>{t('Confirm New Password *')}</label>
                <input
                  type="password"
                  value={formData.confirm_password}
                  onChange={(e) => setFormData({ ...formData, confirm_password: e.target.value })}
                  className={inputClass}
                  required
                />
              </div>
            </FormSection>

            <div className="flex justify-end pt-2 border-t border-slate-100">
              <button type="submit" disabled={loading} className={`${btnPrimary} mt-4`}>
                {loading ? t('Saving…') : t('Change Password')}
              </button>
            </div>
          </form>

          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Password Requirements')}</p>
            <ul className="space-y-2 text-sm text-slate-600">
              <li>{t('• Minimum 8 characters')}</li>
              <li>{t('• Mix of uppercase and lowercase letters recommended')}</li>
              <li>{t('• Include numbers and special characters for better security')}</li>
              <li>{t('• Avoid using common words or personal information')}</li>
            </ul>
          </div>
        </div>
      </div>
    </Layout>
  );
}
