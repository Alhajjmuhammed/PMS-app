'use client';

/* eslint-disable @next/next/no-img-element */
import { useEffect, useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import Link from 'next/link';
import { loginErrorMessage } from '@/lib/authErrors';
import { EyeIcon, EyeSlashIcon } from '@heroicons/react/24/outline';
import { t } from '@/lib/i18n';
import { LanguageSwitch } from '@/components/LanguageBoundary';

export default function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  // Sent here by lib/api.ts because the sign-in was no longer valid
  const [ended, setEnded] = useState(false);
  useEffect(() => { setEnded(new URLSearchParams(window.location.search).get('ended') === '1'); }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      await login(email, password);
    } catch (err: any) {
      setError(loginErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-ink-100 px-4 py-8 sm:px-6">
      {/* Background */}
      <div className="pointer-events-none absolute inset-0" aria-hidden="true">
        <div
          className="absolute inset-0 opacity-[0.05]"
          style={{ backgroundImage: 'radial-gradient(circle at 1px 1px, #0f172a 1px, transparent 0)', backgroundSize: '26px 26px' }}
        />
        <div className="absolute -top-40 right-[-10rem] h-[28rem] w-[28rem] rounded-full bg-brand-600/10 blur-3xl" />
        <div className="absolute -bottom-48 left-[-8rem] h-[26rem] w-[26rem] rounded-full bg-accent-400/15 blur-3xl" />
      </div>

      <div className="relative w-full max-w-4xl overflow-hidden rounded-2xl bg-white shadow-float ring-1 ring-ink-900/5">
        <div className="grid md:grid-cols-2">

          {/* Brand panel */}
          <div className="relative hidden bg-brand-900 md:block">
            <div
              className="absolute inset-0 opacity-[0.12]"
              style={{ backgroundImage: 'radial-gradient(circle at 1px 1px, white 1px, transparent 0)', backgroundSize: '24px 24px' }}
            />
            <div className="absolute -right-16 top-8 h-64 w-64 rounded-full bg-brand-600/30 blur-3xl" />
            <div className="absolute -bottom-20 -left-12 h-56 w-56 rounded-full bg-accent-400/20 blur-3xl" />

            <div className="relative flex h-full min-h-[32rem] flex-col justify-between p-8">
              <div className="flex items-center gap-2.5">
                <img src="/easyfix-mark.png" alt="" className="h-9 w-9" width={85} height={85} />
                <span className="text-sm font-semibold tracking-tight text-white">{t('Easyfix')}{' '}<span className="text-accent-400">{t('PMS')}</span></span>
              </div>

              {/* Illustration: a hotel with a booking card and a room key */}
              <svg viewBox="0 0 320 210" className="w-full max-w-xs" fill="none" aria-hidden="true">
                <rect x="40" y="40" width="130" height="140" rx="10" fill="#fff" fillOpacity="0.08" stroke="#fff" strokeOpacity="0.45" strokeWidth="2.5" />
                <path d="M40 66h130" stroke="#fff" strokeOpacity="0.35" strokeWidth="2.5" />
                <g fill="#fff">
                  <rect x="58" y="82" width="18" height="16" rx="3" fillOpacity="0.35" />
                  <rect x="96" y="82" width="18" height="16" rx="3" fillOpacity="0.5" />
                  <rect x="134" y="82" width="18" height="16" rx="3" fillOpacity="0.35" />
                  <rect x="58" y="112" width="18" height="16" rx="3" fillOpacity="0.5" />
                  <rect x="96" y="112" width="18" height="16" rx="3" fill="#a7cf4e" fillOpacity="1" />
                  <rect x="134" y="112" width="18" height="16" rx="3" fillOpacity="0.35" />
                </g>
                <rect x="92" y="146" width="26" height="34" rx="3" fill="#fff" fillOpacity="0.2" stroke="#fff" strokeOpacity="0.55" strokeWidth="2" />
                <rect x="190" y="70" width="100" height="70" rx="12" fill="#fff" fillOpacity="0.1" stroke="#fff" strokeOpacity="0.55" strokeWidth="2.5" />
                <path d="M206 92h44" stroke="#fff" strokeOpacity="0.7" strokeWidth="5" strokeLinecap="round" />
                <path d="M206 108h68" stroke="#fff" strokeOpacity="0.35" strokeWidth="3" strokeLinecap="round" />
                <path d="M206 122h30" stroke="#a7cf4e" strokeWidth="3" strokeLinecap="round" />
                <circle cx="275" cy="62" r="16" fill="#a7cf4e" />
                <path d="m268 62 5 5 9-10" stroke="#115535" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>

              <div>
                <h2 className="text-2xl font-semibold leading-snug tracking-tight text-white">
                  {t('Reservations, rooms and billing in one place.')}
                </h2>
                <p className="mt-2 max-w-xs text-sm leading-relaxed text-white/75">
                  {t('Check guests in and out, keep rooms ready and settle every folio from one dashboard.')}
                </p>
                <div className="mt-5 flex gap-1.5">
                  <span className="h-1.5 w-6 rounded-full bg-accent-400" />
                  <span className="h-1.5 w-1.5 rounded-full bg-white/30" />
                  <span className="h-1.5 w-1.5 rounded-full bg-white/30" />
                </div>
              </div>
            </div>
          </div>

          {/* Form */}
          <div className="flex flex-col justify-center px-6 py-10 sm:px-10">
            <img src="/easyfix.png" alt={t('Easyfix')} className="h-10 w-auto self-start" width={266} height={85} />
            <LanguageSwitch className="mt-6 text-sm" />
            <h1 className="mt-6 text-2xl font-semibold tracking-tight text-ink-900">{t('Welcome back')}</h1>
            <p className="mt-1 text-sm text-ink-500">{t('Sign in to your hotel account.')}</p>

            <form data-filter onSubmit={handleSubmit} className="mt-7 space-y-5">
              {ended && !error && (
                <div role="status" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-800">{t('You were signed out. Please sign in again.')}</div>
              )}
              {error && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">{error}</div>
              )}
              <div>
                <label className="label" htmlFor="email">{t('Email')}</label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="input"
                />
              </div>
              <div>
                <label className="label" htmlFor="password">{t('Password')}</label>
                <div className="relative">
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="input pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword(!showPassword)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-ink-400 hover:text-ink-700"
                    aria-label={showPassword ? t('Hide password') : t('Show password')}
                  >
                    {showPassword ? <EyeSlashIcon className="h-[18px] w-[18px]" /> : <EyeIcon className="h-[18px] w-[18px]" />}
                  </button>
                </div>
              </div>
              <button
                type="submit"
                disabled={loading}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand-700 py-2.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-800 active:bg-brand-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500/40 focus-visible:ring-offset-1 disabled:pointer-events-none disabled:opacity-45"
              >
                {loading && (
                  <svg className="h-4 w-4 animate-spin" fill="none" viewBox="0 0 24 24">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8v8z" />
                  </svg>
                )}
                {loading ? t('Signing in...') : t('Sign in')}
              </button>
            </form>
            <Link href="/forgot-password" className="link mt-6 self-start text-sm">{t('Forgot your password?')}</Link>
          </div>
        </div>
      </div>
      <p className="relative mt-6 text-xs text-ink-400">{`© ${new Date().getFullYear()} Easyfix · ${t('Property Management System')}`}</p>
    </div>
  );
}
