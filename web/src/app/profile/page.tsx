'use client';

import { useState } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import clsx from 'clsx';
import {
  UserCircleIcon,
  PencilSquareIcon,
  LockClosedIcon,
  BuildingOfficeIcon,
  EnvelopeIcon,
  PhoneIcon,
  ShieldCheckIcon,
  CalendarDaysIcon,
  LanguageIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, SlideOver, SlideOverActions, FormSection, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { hotelTime } from '@/lib/dates';
import { dateLocale, msg, t } from '@/lib/i18n';
import { roleText } from '@/lib/roleText';
import LanguageSelect from '@/components/LanguageSelect';

const ROLE_COLORS: Record<string, string> = {
  ADMIN:        'bg-purple-100 text-purple-700',
  MANAGER:      'bg-blue-100 text-blue-700',
  FRONT_DESK:   'bg-emerald-100 text-emerald-700',
  HOUSEKEEPING: 'bg-amber-100 text-amber-700',
  MAINTENANCE:  'bg-orange-100 text-orange-700',
  ACCOUNTANT:   'bg-teal-100 text-teal-700',
  POS_STAFF:    'bg-pink-100 text-pink-700',
  GUEST:        'bg-slate-100 text-slate-600',
};

const AVATAR_COLORS = [
  'from-blue-500 to-blue-600',
  'from-violet-500 to-violet-600',
  'from-emerald-500 to-emerald-600',
  'from-amber-500 to-amber-600',
  'from-pink-500 to-pink-600',
  'from-teal-500 to-teal-600',
];

function formatDate(str?: string | null) {
  if (!str) return '—';
  return hotelTime(str).toLocaleDateString(dateLocale(), { year: 'numeric', month: 'long', day: 'numeric' });
}

export default function ProfilePage() {
  const { user, refreshUser } = useAuth();

  // profile form state
  const [editMode, setEditMode] = useState(false);
  const [profileForm, setProfileForm] = useState({ first_name: '', last_name: '', phone: '' });
  const [savingProfile, setSavingProfile] = useState(false);

  // password form state
  const [pwForm, setPwForm] = useState({ old_password: '', new_password: '', confirm_password: '' });
  const [savingPw, setSavingPw] = useState(false);
  const [showPwSection, setShowPwSection] = useState(false);

  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  // Filled when it is opened, not while somebody types (the account is read again every few minutes)
  const openEdit = () => {
    setProfileForm({
      first_name: user?.first_name ?? '',
      last_name: user?.last_name ?? '',
      phone: (user as any)?.phone ?? '',
    });
    setEditMode(true);
  };
  const openPassword = () => {
    setPwForm({ old_password: '', new_password: '', confirm_password: '' });
    setShowPwSection(true);
  };

  const avatarColor = AVATAR_COLORS[(user?.id ?? 0) % AVATAR_COLORS.length];
  const initials = `${user?.first_name?.[0] ?? ''}${user?.last_name?.[0] ?? ''}`.toUpperCase() || '?';
  const roleLabel = user?.is_superuser
    ? t('System Admin')
    : roleText(user);
  const roleColor = user?.is_superuser
    ? 'bg-amber-100 text-amber-800'
    : (ROLE_COLORS[user?.role ?? ''] ?? 'bg-slate-100 text-slate-600');

  const handleProfileSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profileForm.first_name.trim()) {
      showToast(t('First name is required'), false);
      return;
    }
    setSavingProfile(true);
    try {
      await api.patch('/api/v1/auth/me/', profileForm);
      await refreshUser();
      setEditMode(false);
      showToast(t('Profile updated successfully'));
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to update profile')), false);
    } finally {
      setSavingProfile(false);
    }
  };

  const handlePasswordSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pwForm.new_password !== pwForm.confirm_password) {
      showToast(t('New passwords do not match'), false);
      return;
    }
    if (pwForm.new_password.length < 8) {
      showToast(t('Password must be at least 8 characters'), false);
      return;
    }
    setSavingPw(true);
    try {
      await api.post('/api/v1/auth/change-password/', {
        old_password: pwForm.old_password,
        new_password: pwForm.new_password,
        confirm_password: pwForm.confirm_password,
      });
      setPwForm({ old_password: '', new_password: '', confirm_password: '' });
      setShowPwSection(false);
      showToast(t('Password changed successfully. Please log in again.'));
    } catch (err: any) {
      showToast(apiErrorMessage(err, t('Failed to change password')), false);
    } finally {
      setSavingPw(false);
    }
  };


  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={UserCircleIcon}
          title={t('My Profile')}
          subtitle={t('Manage your account information and password')}
          actions={<>
            <button onClick={openPassword} className={btnSecondary}>
              <LockClosedIcon className="w-4 h-4" />{' '}{t('Change Password')}
            </button>
            <button onClick={openEdit} className={btnPrimary}>
              <PencilSquareIcon className="w-4 h-4" />{' '}{t('Edit Profile')}
            </button>
          </>}
        />

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
          {/* Profile Card */}
          <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden">
            {/* Avatar bar */}
            <div className="bg-gradient-to-r from-slate-800 to-slate-900 px-6 py-8 flex items-center gap-5">
              <div
                className={clsx(
                  'w-20 h-20 rounded-2xl bg-gradient-to-br flex items-center justify-center text-white text-2xl font-bold shadow-lg flex-shrink-0',
                  avatarColor,
                )}
              >
                {initials}
              </div>
              <div className="min-w-0">
                <h2 className="text-white text-xl font-bold leading-tight">
                  {user?.first_name} {user?.last_name}
                </h2>
                <p className="text-slate-400 text-sm mt-0.5">{user?.email}</p>
                <span
                  className={clsx(
                    'inline-block mt-2 px-2.5 py-0.5 rounded-full text-xs font-semibold',
                    roleColor,
                  )}
                >
                  {roleLabel}
                </span>
              </div>
            </div>

            {/* Info */}
            <div className="p-6">
              <div className="flex items-center justify-between mb-4">
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{t('Account Details')}</p>
                <button
                  onClick={openEdit}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-brand-600 hover:text-brand-700 px-3 py-1.5 rounded-lg hover:bg-brand-50 transition-colors"
                >
                  <PencilSquareIcon className="w-4 h-4" />
                  {t('Edit')}
                </button>
              </div>
              <dl className="space-y-3">
                <Row icon={<UserCircleIcon className="w-4 h-4" />} label={t('Full Name')}>
                  {user?.first_name} {user?.last_name}
                </Row>
                <Row icon={<EnvelopeIcon className="w-4 h-4" />} label={t('Email')}>
                  {user?.email}
                </Row>
                <Row icon={<PhoneIcon className="w-4 h-4" />} label={t('Phone')}>
                  {(user as any)?.phone || <span className="text-slate-400 italic">{t('Not set')}</span>}
                </Row>
                <Row icon={<ShieldCheckIcon className="w-4 h-4" />} label={t('Role')}>
                  <span className={clsx('px-2 py-0.5 rounded-full text-xs font-semibold', roleColor)}>
                    {roleLabel}
                  </span>
                </Row>
                {user?.assigned_property && (
                  <Row icon={<BuildingOfficeIcon className="w-4 h-4" />} label={t('Property')}>
                    {user.assigned_property.name}
                  </Row>
                )}
                <Row icon={<LanguageIcon className="w-4 h-4" />} label={t('Language')}>
                  <LanguageSelect />
                </Row>
                <Row icon={<CalendarDaysIcon className="w-4 h-4" />} label={t('Member since')}>
                  {formatDate((user as any)?.date_joined)}
                </Row>
              </dl>
            </div>
          </div>

          {/* Security */}
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{t('Security')}</p>
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                <LockClosedIcon className="w-5 h-5 text-brand-600" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-800">{t('Change Password')}</p>
                <p className="text-xs text-slate-500">{t('Update your account password')}</p>
              </div>
            </div>
            <button onClick={openPassword} className={clsx(btnSecondary, 'w-full')}>
              {t('Change')}
            </button>
          </div>
        </div>
      </div>

      {/* ── Edit profile slide-over ── */}
      <SlideOver
        open={editMode}
        onClose={() => setEditMode(false)}
        icon={UserCircleIcon}
        title={t('Edit Profile')}
        subtitle={t('Update your personal details')}
        onSubmit={handleProfileSave}
        footer={<SlideOverActions onCancel={() => setEditMode(false)} saving={savingProfile} saveLabel={t('Save Changes')} />}
      >
        <FormSection title={t('Personal Information')}>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('First Name')} *</label>
              <input
                required
                value={profileForm.first_name}
                onChange={(e) => setProfileForm((p) => ({ ...p, first_name: e.target.value }))}
                className={inputClass}
              />
            </div>
            <div>
              <label className={labelClass}>{t('Last Name')}</label>
              <input
                value={profileForm.last_name}
                onChange={(e) => setProfileForm((p) => ({ ...p, last_name: e.target.value }))}
                className={inputClass}
              />
            </div>
          </div>
          <div>
            <label className={labelClass}>{t('Phone')}</label>
            <input
              type="tel"
              placeholder="+255 7XX XXX XXX"
              value={profileForm.phone}
              onChange={(e) => setProfileForm((p) => ({ ...p, phone: e.target.value }))}
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>

      {/* ── Change password slide-over ── */}
      <SlideOver
        open={showPwSection}
        onClose={() => setShowPwSection(false)}
        icon={LockClosedIcon}
        title={t('Change Password')}
        subtitle={t('Update your account password')}
        onSubmit={handlePasswordSave}
        footer={<SlideOverActions onCancel={() => setShowPwSection(false)} saving={savingPw} saveLabel={t('Update Password')} savingLabel={t('Updating…')} />}
      >
        <FormSection title={t('Password')}>
          <div>
            <label className={labelClass}>{t('Current Password')}</label>
            <input
              type="password"
              required
              value={pwForm.old_password}
              onChange={(e) => setPwForm((p) => ({ ...p, old_password: e.target.value }))}
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>{t('New Password')}</label>
            <input
              type="password"
              required
              minLength={8}
              value={pwForm.new_password}
              onChange={(e) => setPwForm((p) => ({ ...p, new_password: e.target.value }))}
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>{t('Confirm New Password')}</label>
            <input
              type="password"
              required
              value={pwForm.confirm_password}
              onChange={(e) => setPwForm((p) => ({ ...p, confirm_password: e.target.value }))}
              className={clsx(
                inputClass,
                pwForm.confirm_password && pwForm.confirm_password !== pwForm.new_password && 'border-red-300',
              )}
            />
            {pwForm.confirm_password && pwForm.confirm_password !== pwForm.new_password && (
              <p className="text-xs text-red-500 mt-1">{t('Passwords do not match')}</p>
            )}
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}


function Row({
  icon,
  label,
  children,
}: {
  icon: React.ReactNode;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-start gap-3 py-2 border-b border-slate-50 last:border-0">
      <span className="text-slate-400 mt-0.5 flex-shrink-0">{icon}</span>
      <dt className="text-xs font-semibold text-slate-500 w-28 flex-shrink-0 mt-0.5">{label}</dt>
      <dd className="min-w-0 break-words text-sm font-medium text-slate-800">{children}</dd>
    </div>
  );
}
