'use client';

import { useState } from 'react';
import Layout from '@/components/Layout';
import Card from '@/components/Card';
import Button from '@/components/Button';
import Input from '@/components/Input';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t } from '@/lib/i18n';

export default function ForgotPasswordPage() {
  const [step, setStep] = useState(1);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);

  const showMsg = (text: string, ok = true) => setMessage({ text, ok });

  const handleSendCode = async (e: React.FormEvent) => {
    e.preventDefault();
    
    try {
      setLoading(true);
      await api.post('/api/v1/accounts/password-reset/request/', { email });
      showMsg(t('Reset code sent to your email!'), true);
      setStep(2);
    } catch (error) {
      showMsg(apiErrorMessage(error, t('Failed to send reset code. Please check your email address.')), false);
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();

    if (newPassword !== confirmPassword) {
      showMsg(t('Passwords do not match'), false);
      return;
    }

    if (newPassword.length < 8) {
      showMsg(t('Password must be at least 8 characters'), false);
      return;
    }

    try {
      setLoading(true);
      await api.post('/api/v1/accounts/password-reset/confirm/', {
        email,
        code,
        new_password: newPassword,
      });
      showMsg(t('Password reset successfully! Redirecting…'), true);
      setTimeout(() => { window.location.href = '/login'; }, 1500);
    } catch (error) {
      showMsg(apiErrorMessage(error, t('Failed to reset password. Please check your code.')), false);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="max-w-md w-full space-y-8">
        <div className="text-center">
          <h2 className="text-3xl font-bold text-gray-900">{t('Reset Password')}</h2>
          <p className="mt-2 text-sm text-gray-600">
            {step === 1 ? t('Enter your email to receive a reset code') : t('Enter the code and your new password')}
          </p>
        </div>

        {message && (
          <div className={`px-4 py-3 rounded-lg text-sm font-medium ${message.ok ? 'bg-green-50 text-green-800 border border-green-200' : 'bg-red-50 text-red-800 border border-red-200'}`}>
            {message.text}
          </div>
        )}

        {step === 1 ? (
          <Card>
            <form data-filter onSubmit={handleSendCode} className="space-y-4">
              <Input
                label={t('Email Address')}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                required
              />

              <Button type="submit" isLoading={loading} fullWidth>
                {t('Send Reset Code')}
              </Button>

              <div className="text-center">
                <a href="/login" className="text-sm text-primary-600 hover:text-primary-700">
                  {t('Back to Login')}
                </a>
              </div>
            </form>
          </Card>
        ) : (
          <Card>
            <form data-filter onSubmit={handleResetPassword} className="space-y-4">
              <Input
                label={t('Reset Code')}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder={t('Enter 6-digit code')}
                required
              />

              <Input
                label={t('New Password')}
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                helperText={t('Must be at least 8 characters')}
                required
              />

              <Input
                label={t('Confirm Password')}
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />

              <Button type="submit" isLoading={loading} fullWidth>
                {t('Reset Password')}
              </Button>

              <div className="text-center space-y-2">
                <button
                  type="button"
                  onClick={() => setStep(1)}
                  className="text-sm text-primary-600 hover:text-primary-700 block w-full"
                >
                  {t('Didn\'t receive code? Try again')}
                </button>
                <a href="/login" className="text-sm text-gray-600 hover:text-gray-700 block">
                  {t('Back to Login')}
                </a>
              </div>
            </form>
          </Card>
        )}
      </div>
    </div>
  );
}
