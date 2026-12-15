'use client';

import { useState } from 'react';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { LANGUAGES, getLanguage } from '@/lib/i18n';
import { inputClass } from './ui';

/** The signed-in user's own language: kept on the account, so it follows him to every device. */
export default function LanguageSelect({ id }: { id?: string }) {
  const { refreshUser } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const change = async (language: string) => {
    setBusy(true);
    setError('');
    try {
      await api.patch('/api/v1/auth/me/', { language });
      await refreshUser();   // draws the app again in the new language
    } catch (err) {
      setError(apiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <select id={id} value={getLanguage()} disabled={busy} onChange={(e) => change(e.target.value)}
        aria-label="Language / Lugha" className={inputClass}>
        {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
      </select>
      {error && <p className="mt-1 text-xs text-red-600">{error}</p>}
    </>
  );
}
