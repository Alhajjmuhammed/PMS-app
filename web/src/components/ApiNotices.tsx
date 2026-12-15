'use client';

/**
 * Shows the messages lib/api.ts announces for every page (a refused action: the
 * server's 403 `detail`), bottom-right, so a refusal is never silent.
 */
import { useEffect, useState } from 'react';
import { ExclamationTriangleIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { API_NOTICE_EVENT, ApiNotice } from '@/lib/apiErrors';
import { t } from '@/lib/i18n';

interface Shown extends ApiNotice {
  id: number;
}

let seq = 0;

export default function ApiNotices() {
  const [notices, setNotices] = useState<Shown[]>([]);

  useEffect(() => {
    const onNotice = (e: Event) => {
      const detail = (e as CustomEvent<ApiNotice>).detail;
      if (!detail?.message) return;
      const id = ++seq;
      setNotices((prev) => {
        // The same refusal from several parallel requests is shown once.
        if (prev.some((n) => n.message === detail.message)) return prev;
        return [...prev.slice(-3), { ...detail, id }];
      });
      setTimeout(() => setNotices((prev) => prev.filter((n) => n.id !== id)), 7000);
    };
    window.addEventListener(API_NOTICE_EVENT, onNotice);
    return () => window.removeEventListener(API_NOTICE_EVENT, onNotice);
  }, []);

  if (!notices.length) return null;
  return (
    <div className="fixed bottom-5 right-5 z-[70] flex w-[min(24rem,calc(100vw-2.5rem))] flex-col gap-2" role="status" aria-live="polite">
      {notices.map((n) => (
        <div key={n.id} className="flex items-start gap-3 rounded-xl bg-red-600 px-4 py-3 text-sm font-medium text-white shadow-lg">
          <ExclamationTriangleIcon className="mt-0.5 h-5 w-5 flex-shrink-0" />
          <div className="min-w-0 flex-1">
            <p>{n.message}</p>
            {n.permission && n.permission !== 'system_admin' && (
              <p className="mt-0.5 text-xs font-normal text-white/80">{t('Needed permission: {permission}', { permission: n.permission })}</p>
            )}
          </div>
          <button
            type="button"
            onClick={() => setNotices((prev) => prev.filter((x) => x.id !== n.id))}
            className="rounded p-0.5 text-white/80 hover:bg-white/10 hover:text-white"
            aria-label={t('Dismiss')}
          >
            <XMarkIcon className="h-4 w-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
