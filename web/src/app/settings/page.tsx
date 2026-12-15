'use client';

import { useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import Layout from '@/components/Layout';
import Link from 'next/link';
import { authService } from '@/lib/auth';
import { apiErrorMessage } from '@/lib/apiErrors';
import { isRouteAllowed } from '@/lib/routes';
import {
  Cog6ToothIcon, ShieldCheckIcon, DevicePhoneMobileIcon, EnvelopeIcon, ChatBubbleLeftRightIcon,
  ShieldExclamationIcon, KeyIcon, ChevronRightIcon, BellIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, Tabs, SlideOver, SlideOverActions, FormSection, DetailSection, Toast,
  btnPrimary, labelClass, inputClass,
} from '@/components/ui';
import LanguageSelect from '@/components/LanguageSelect';
import { msg, t } from '@/lib/i18n';

export default function SettingsPage() {
  const { user, refreshUser, permissions, isSystemAdmin, actingProperty } = useAuth();
  const moreLinks = [
    { href: '/settings/password', label: t('Change password'), desc: t('Set a new password for your account'), icon: KeyIcon },
    { href: '/settings/notifications', label: t('Notification preferences'), desc: t('What you want to be told about, on the web and on your phone'), icon: BellIcon },
    { href: '/settings/guest-emails', label: t('Emails to guests'), desc: t('Which emails guests get about their booking, and what was sent'), icon: EnvelopeIcon },
    { href: '/settings/email-templates', label: t('Email templates'), desc: t('Your own words for the emails to guests'), icon: EnvelopeIcon },
  ].filter((l) => isRouteAllowed(l.href, user, permissions));
  const [showMFASetup, setShowMFASetup] = useState(false);
  const [mfaMethod, setMfaMethod] = useState<'TOTP' | 'EMAIL' | 'SMS'>('TOTP');
  const [qrCode, setQrCode] = useState('');
  const [backupCodes, setBackupCodes] = useState<string[]>([]);
  const [verificationCode, setVerificationCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [mfaEnabled, setMfaEnabled] = useState(false);
  const [mfaMessage, setMfaMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [showDisableMFA, setShowDisableMFA] = useState(false);
  const [disableCode, setDisableCode] = useState('');

  const showMfaMsg = (text: string, ok = true) => {
    setMfaMessage({ text, ok });
    setTimeout(() => setMfaMessage(null), 3500);
  };

  const handleSetupMFA = async () => {
    setLoading(true);
    try {
      const response = await authService.setupMFA(mfaMethod);
      if (response.qr_code) {
        setQrCode(response.qr_code);
      }
      setBackupCodes(response.backup_codes);
      setShowMFASetup(true);
    } catch (error: any) {
      showMfaMsg(apiErrorMessage(error, t('Failed to setup MFA')), false);
    } finally {
      setLoading(false);
    }
  };

  const handleEnableMFA = async () => {
    if (!verificationCode) {
      showMfaMsg(t('Please enter the verification code'), false);
      return;
    }

    setLoading(true);
    try {
      await authService.enableMFA(verificationCode, mfaMethod);
      showMfaMsg(t('MFA enabled successfully!'));
      setMfaEnabled(true);
      setShowMFASetup(false);
      await refreshUser();
    } catch (error: any) {
      showMfaMsg(apiErrorMessage(error, t('Failed to enable MFA')), false);
    } finally {
      setLoading(false);
    }
  };

  const handleDisableMFA = async () => {
    if (!disableCode) {
      showMfaMsg(t('Please enter the verification code'), false);
      return;
    }
    try {
      await authService.disableMFA(disableCode);
      showMfaMsg(t('MFA disabled successfully'));
      setMfaEnabled(false);
      setShowDisableMFA(false);
      setDisableCode('');
      await refreshUser();
    } catch (error: any) {
      showMfaMsg(apiErrorMessage(error, t('Failed to disable MFA')), false);
    }
  };

  const isMfaOn = mfaEnabled || user?.mfa_enabled;
  const closeDisable = () => { setShowDisableMFA(false); setDisableCode(''); };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={mfaMessage && { msg: mfaMessage.text, ok: mfaMessage.ok }} />

        <PageHeader icon={Cog6ToothIcon} title={t('Settings')} subtitle={t('Your profile and account security')} />

        {/* Profile Information */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <DetailSection title={t('Profile Information')} rows={[
            [t('Name'), `${user?.first_name ?? ''} ${user?.last_name ?? ''}`.trim()],
            [t('Email'), user?.email],
            [t('Role'), isSystemAdmin ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-purple-100 text-purple-800">
                ★ {t('System Admin')}
              </span>
            ) : (
              t(user?.custom_role?.name ?? (user?.role === 'ADMIN' ? msg('Owner (Admin)') : user?.role?.replace(/_/g, ' ') ?? ''))
            )],
            [t('Property'), isSystemAdmin
              ? <span className="text-purple-700 font-medium">{actingProperty ? t('{name} (chosen)', { name: actingProperty.name }) : t('All Properties (Platform)')}</span>
              : user?.assigned_property?.name || '—'],
          ]} />
        </div>

        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <FormSection title={t('Language')}>
            <div className="max-w-sm">
              <label className="sr-only" htmlFor="language">{t('Language')}</label>
              <LanguageSelect id="language" />
              <p className="mt-1 text-xs text-slate-500">{t('Saved on your account at once, for every device you sign in on.')}</p>
            </div>
          </FormSection>
        </div>

        {/* Security Settings */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{t('Security')}</p>
          <div className="flex justify-between items-center gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                <ShieldCheckIcon className="w-5 h-5 text-brand-600" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-slate-800">{t('Multi-Factor Authentication')}</h4>
                <p className="text-sm text-slate-500">
                  {isMfaOn
                    ? t('MFA is currently enabled')
                    : t('Add an extra layer of security to your account')}
                </p>
              </div>
            </div>
            {isMfaOn ? (
              <button
                onClick={() => setShowDisableMFA(true)}
                className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-white bg-red-600 hover:bg-red-700 transition-colors shadow-sm"
              >
                {t('Disable MFA')}
              </button>
            ) : (
              <button onClick={handleSetupMFA} disabled={loading} className={btnPrimary}>
                {loading ? t('Loading…') : t('Setup MFA')}
              </button>
            )}
          </div>

          {!isMfaOn && (
            <Tabs
              active={mfaMethod}
              onChange={setMfaMethod}
              tabs={[
                { key: 'TOTP', label: t('Authenticator App'), icon: DevicePhoneMobileIcon },
                { key: 'EMAIL', label: t('Email'), icon: EnvelopeIcon },
                { key: 'SMS', label: t('SMS'), icon: ChatBubbleLeftRightIcon },
              ]}
            />
          )}
        </div>

        {moreLinks.length > 0 && (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-2">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">{t('More settings')}</p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {moreLinks.map(({ href, label, desc, icon: Icon }) => (
                <Link key={href} href={href}
                  className="flex items-center gap-3 rounded-xl border border-slate-100 px-4 py-3 hover:border-brand-200 hover:bg-brand-50/40">
                  <Icon className="w-5 h-5 text-brand-600 flex-shrink-0" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-slate-800">{label}</span>
                    <span className="block text-xs text-slate-500">{desc}</span>
                  </span>
                  <ChevronRightIcon className="w-4 h-4 text-slate-400" />
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* MFA Setup panel */}
      <SlideOver
        open={showMFASetup}
        onClose={() => setShowMFASetup(false)}
        icon={ShieldCheckIcon}
        title={t('Setup Multi-Factor Authentication')}
        subtitle={mfaMethod === 'TOTP' ? t('Authenticator App') : mfaMethod === 'EMAIL' ? t('Email') : t('SMS')}
        footer={<SlideOverActions onCancel={() => setShowMFASetup(false)} onSave={handleEnableMFA} saving={loading} saveLabel={t('Enable MFA')} savingLabel={t('Enabling…')} />}
      >
        {qrCode && mfaMethod === 'TOTP' && (
          <div className="text-center">
            <p className="text-sm text-gray-600 mb-4">
              {t('Scan this QR code with Google Authenticator or Authy')}
            </p>
            <img src={qrCode} alt={t('QR Code')} className="mx-auto w-full max-w-xs" />
          </div>
        )}

        {mfaMethod === 'EMAIL' && (
          <p className="text-sm text-gray-600">
            {t('A verification code has been sent to your email')}
          </p>
        )}

        {mfaMethod === 'SMS' && (
          <p className="text-sm text-gray-600">
            {t('A verification code has been sent to your phone')}
          </p>
        )}

        <FormSection title={t('Verification')}>
          <div>
            <label className={labelClass}>{t('Verification Code')}</label>
            <input
              placeholder={t('Enter 6-digit code')}
              value={verificationCode}
              onChange={(e) => setVerificationCode(e.target.value)}
              className={inputClass}
            />
          </div>
        </FormSection>

        {backupCodes.length > 0 && (
          <FormSection title={t('Backup Codes (Save these securely)')}>
            <div className="bg-slate-50 p-4 rounded-xl grid grid-cols-2 gap-2">
              {backupCodes.map((code, index) => (
                <code key={index} className="text-sm font-mono">
                  {code}
                </code>
              ))}
            </div>
          </FormSection>
        )}
      </SlideOver>

      {/* Disable MFA panel */}
      <SlideOver
        open={showDisableMFA}
        onClose={closeDisable}
        icon={ShieldExclamationIcon}
        title={t('Disable MFA')}
        subtitle={t('Turn off multi-factor authentication')}
        footer={<>
          <button type="button" onClick={closeDisable} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Cancel')}
          </button>
          <button type="button" onClick={handleDisableMFA} disabled={loading}
            className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60">
            {t('Disable MFA')}
          </button>
        </>}
      >
        <p className="text-sm text-gray-600">{t('Enter your verification code to disable multi-factor authentication.')}</p>
        <FormSection title={t('Verification')}>
          <div>
            <label className={labelClass}>{t('Verification Code')}</label>
            <input
              type="text"
              value={disableCode}
              onChange={(e) => setDisableCode(e.target.value)}
              placeholder={t('Verification code')}
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}
