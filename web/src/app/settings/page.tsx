'use client';

import { useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import Layout from '@/components/Layout';
import { authService } from '@/lib/auth';
import {
  Cog6ToothIcon, ShieldCheckIcon, DevicePhoneMobileIcon, EnvelopeIcon, ChatBubbleLeftRightIcon,
  ShieldExclamationIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, Tabs, SlideOver, SlideOverActions, FormSection, DetailSection, Toast,
  btnPrimary, labelClass, inputClass,
} from '@/components/ui';

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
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
      showMfaMsg(error.response?.data?.error || 'Failed to setup MFA', false);
    } finally {
      setLoading(false);
    }
  };

  const handleEnableMFA = async () => {
    if (!verificationCode) {
      showMfaMsg('Please enter the verification code', false);
      return;
    }

    setLoading(true);
    try {
      await authService.enableMFA(verificationCode, mfaMethod);
      showMfaMsg('MFA enabled successfully!');
      setMfaEnabled(true);
      setShowMFASetup(false);
      await refreshUser();
    } catch (error: any) {
      showMfaMsg(error.response?.data?.error || 'Failed to enable MFA', false);
    } finally {
      setLoading(false);
    }
  };

  const handleDisableMFA = async () => {
    if (!disableCode) {
      showMfaMsg('Please enter the verification code', false);
      return;
    }
    try {
      await authService.disableMFA(disableCode);
      showMfaMsg('MFA disabled successfully');
      setMfaEnabled(false);
      setShowDisableMFA(false);
      setDisableCode('');
      await refreshUser();
    } catch (error: any) {
      showMfaMsg(error.response?.data?.error || 'Failed to disable MFA', false);
    }
  };

  const isMfaOn = mfaEnabled || user?.mfa_enabled;
  const closeDisable = () => { setShowDisableMFA(false); setDisableCode(''); };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={mfaMessage && { msg: mfaMessage.text, ok: mfaMessage.ok }} />

        <PageHeader icon={Cog6ToothIcon} title="Settings" subtitle="Your profile and account security" />

        {/* Profile Information */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <DetailSection title="Profile Information" rows={[
            ['Name', `${user?.first_name ?? ''} ${user?.last_name ?? ''}`.trim()],
            ['Email', user?.email],
            ['Role', user?.is_superuser ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold bg-purple-100 text-purple-800">
                ★ Super Admin
              </span>
            ) : (
              user?.role?.replace('_', ' ')
            )],
            ['Property', user?.is_superuser
              ? <span className="text-purple-700 font-medium">All Properties (Platform)</span>
              : user?.assigned_property?.name || 'N/A'],
          ]} />
        </div>

        {/* Security Settings */}
        <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-4">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Security</p>
          <div className="flex justify-between items-center gap-4 flex-wrap">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                <ShieldCheckIcon className="w-5 h-5 text-brand-600" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-slate-800">Multi-Factor Authentication</h4>
                <p className="text-sm text-slate-500">
                  {isMfaOn
                    ? 'MFA is currently enabled'
                    : 'Add an extra layer of security to your account'}
                </p>
              </div>
            </div>
            {isMfaOn ? (
              <button
                onClick={() => setShowDisableMFA(true)}
                className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-white bg-red-600 hover:bg-red-700 transition-colors shadow-sm"
              >
                Disable MFA
              </button>
            ) : (
              <button onClick={handleSetupMFA} disabled={loading} className={btnPrimary}>
                {loading ? 'Loading…' : 'Setup MFA'}
              </button>
            )}
          </div>

          {!isMfaOn && (
            <Tabs
              active={mfaMethod}
              onChange={setMfaMethod}
              tabs={[
                { key: 'TOTP', label: 'Authenticator App', icon: DevicePhoneMobileIcon },
                { key: 'EMAIL', label: 'Email', icon: EnvelopeIcon },
                { key: 'SMS', label: 'SMS', icon: ChatBubbleLeftRightIcon },
              ]}
            />
          )}
        </div>
      </div>

      {/* MFA Setup panel */}
      <SlideOver
        open={showMFASetup}
        onClose={() => setShowMFASetup(false)}
        icon={ShieldCheckIcon}
        title="Setup Multi-Factor Authentication"
        subtitle={mfaMethod === 'TOTP' ? 'Authenticator App' : mfaMethod === 'EMAIL' ? 'Email' : 'SMS'}
        footer={<SlideOverActions onCancel={() => setShowMFASetup(false)} onSave={handleEnableMFA} saving={loading} saveLabel="Enable MFA" savingLabel="Enabling…" />}
      >
        {qrCode && mfaMethod === 'TOTP' && (
          <div className="text-center">
            <p className="text-sm text-gray-600 mb-4">
              Scan this QR code with Google Authenticator or Authy
            </p>
            <img src={qrCode} alt="QR Code" className="mx-auto max-w-xs" />
          </div>
        )}

        {mfaMethod === 'EMAIL' && (
          <p className="text-sm text-gray-600">
            A verification code has been sent to your email
          </p>
        )}

        {mfaMethod === 'SMS' && (
          <p className="text-sm text-gray-600">
            A verification code has been sent to your phone
          </p>
        )}

        <FormSection title="Verification">
          <div>
            <label className={labelClass}>Verification Code</label>
            <input
              placeholder="Enter 6-digit code"
              value={verificationCode}
              onChange={(e) => setVerificationCode(e.target.value)}
              className={inputClass}
            />
          </div>
        </FormSection>

        {backupCodes.length > 0 && (
          <FormSection title="Backup Codes (Save these securely)">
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
        title="Disable MFA"
        subtitle="Turn off multi-factor authentication"
        footer={<>
          <button type="button" onClick={closeDisable} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            Cancel
          </button>
          <button type="button" onClick={handleDisableMFA} disabled={loading}
            className="px-5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60">
            Disable MFA
          </button>
        </>}
      >
        <p className="text-sm text-gray-600">Enter your verification code to disable multi-factor authentication.</p>
        <FormSection title="Verification">
          <div>
            <label className={labelClass}>Verification Code</label>
            <input
              type="text"
              value={disableCode}
              onChange={(e) => setDisableCode(e.target.value)}
              placeholder="Verification code"
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}
