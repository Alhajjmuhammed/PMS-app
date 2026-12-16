'use client';

import { Fragment, ReactNode, useEffect, useSyncExternalStore } from 'react';
import { LANGUAGES, Language, deviceLanguage, getLanguage, getPlace, onLanguageChange, setDeviceLanguage, setLanguage } from '@/lib/i18n';

export function useLanguage(): Language {
  return useSyncExternalStore(onLanguageChange, getLanguage, () => 'en');
}

/** Draws everything inside again when the language or the hotel's place changes, so every t() is re-read. */
export default function LanguageBoundary({ children }: { children: ReactNode }) {
  const language = useLanguage();
  const place = useSyncExternalStore(onLanguageChange, getPlace, () => '');
  // After hydration: the server always draws English. A signed-in user's own language
  // follows from /auth/me (AuthContext).
  useEffect(() => { setLanguage(deviceLanguage()); }, []);
  return <Fragment key={language + place}>{children}</Fragment>;
}

/** English | Kiswahili on the sign-in pages (kept on this device). */
export function LanguageSwitch({ className }: { className?: string }) {
  const language = useLanguage();
  return (
    <div className={className} role="group" aria-label="Language / Lugha">
      {LANGUAGES.map(({ code, name }, i) => (
        <span key={code}>
          {i > 0 && <span className="mx-2 text-ink-300" aria-hidden="true">|</span>}
          <button
            type="button"
            lang={code}
            aria-pressed={language === code}
            onClick={() => setDeviceLanguage(code)}
            className={language === code ? 'font-semibold text-brand-800' : 'text-ink-500 hover:text-ink-800'}
          >
            {name}
          </button>
        </span>
      ))}
    </div>
  );
}
