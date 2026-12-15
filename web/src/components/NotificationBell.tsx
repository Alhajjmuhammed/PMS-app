'use client';

/**
 * The signed-in person's notifications (new booking, room to clean, ...): a bell with the
 * number of unread ones. Asks the server every minute, only while the window is visible.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import clsx from 'clsx';
import { BellIcon } from '@heroicons/react/24/outline';
import api from '@/lib/api';
import { useAuth } from '@/contexts/AuthContext';
import { moduleOn } from '@/lib/permissions';
import { t, tServer } from '@/lib/i18n';

const BASE = '/api/v1/notifications/';
export const POLL_MS = 60 * 1000;
const SHOWN = 12;

interface Note {
  id: number;
  title: string;
  message: string;
  link: string;
  is_read: boolean;
  created_at: string;
}

/** "5m ago" */
function ago(time: string): string {
  const minutes = Math.floor((Date.now() - new Date(time).getTime()) / 60000);
  if (minutes < 1) return t('Just now');
  if (minutes < 60) return t('{count}m ago', { count: minutes });
  if (minutes < 1440) return t('{count}h ago', { count: Math.floor(minutes / 60) });
  return t('{count}d ago', { count: Math.floor(minutes / 1440) });
}

export default function NotificationBell() {
  const { user, isSystemAdmin } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [failed, setFailed] = useState(false);
  const alive = useRef(true);
  // Staff of a hotel get notifications; the system administrator belongs to none.
  const on = !!user && !isSystemAdmin && moduleOn(user, 'notifications');

  const count = useCallback(async () => {
    try {
      const r = await api.get(`${BASE}unread/`, { params: { page: 1, page_size: 1 }, quiet: true });
      if (alive.current) setUnread(r.data?.count ?? 0);
    } catch { /* no connection: keep the last number, ask again in a minute */ }
  }, []);

  const list = useCallback(async () => {
    try {
      const r = await api.get(BASE, { params: { page: 1, page_size: SHOWN }, quiet: true });
      if (alive.current) { setNotes(r.data?.results ?? []); setFailed(false); }
    } catch {
      if (alive.current) setFailed(true);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    if (!on) return () => { alive.current = false; };
    const ask = () => { if (document.visibilityState === 'visible') count(); };
    ask();
    const timer = setInterval(ask, POLL_MS);
    document.addEventListener('visibilitychange', ask);
    return () => {
      alive.current = false;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', ask);
    };
  }, [on, count]);

  if (!on) return null;

  const toggle = () => {
    if (!open) { list(); count(); }
    setOpen(!open);
  };

  const openNote = async (note: Note) => {
    setOpen(false);
    if (!note.is_read) {
      setUnread((n) => Math.max(0, n - 1));
      api.post(`${BASE}${note.id}/read/`, undefined, { quiet: true }).catch(() => undefined);
    }
    if (/^\/(?!\/)/.test(note.link)) router.push(note.link);
  };

  const readAll = async () => {
    try {
      await api.post(`${BASE}read-all/`, undefined, { quiet: true });
      setUnread(0);
      setNotes((all) => all && all.map((n) => ({ ...n, is_read: true })));
    } catch { setFailed(true); }
  };

  return (
    <div className="relative">
      <button type="button" onClick={toggle} aria-expanded={open}
        aria-label={unread ? t('Notifications, {unread} unread', { unread }) : t('Notifications')}
        className="relative rounded-lg p-2 text-ink-600 hover:bg-ink-100 hover:text-ink-900">
        <BellIcon className="h-5 w-5" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-[1.1rem] rounded-full bg-red-600 px-1 text-center text-[10px] font-semibold leading-[1.1rem] text-white">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>
      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div className="fixed right-2 z-40 mt-1.5 w-[min(22rem,calc(100vw-1rem))] overflow-hidden rounded-xl border border-ink-200 bg-white shadow-float sm:absolute sm:right-0">
            <div className="flex items-center justify-between border-b border-ink-100 px-4 py-3">
              <p className="text-sm font-medium text-ink-900">{t('Notifications')}</p>
              {unread > 0 && (
                <button type="button" onClick={readAll} className="text-xs font-semibold text-brand-600 hover:text-brand-700">
                  {t('Mark all as read')}
                </button>
              )}
            </div>
            <div className="max-h-96 overflow-y-auto">
              {failed ? (
                <p className="px-4 py-6 text-center text-sm text-ink-500">{t('The notifications cannot be loaded now.')}</p>
              ) : notes === null ? (
                <p className="px-4 py-6 text-center text-sm text-ink-500">{t('Loading…')}</p>
              ) : notes.length === 0 ? (
                <p className="px-4 py-6 text-center text-sm text-ink-500">{t('No notifications yet.')}</p>
              ) : notes.map((n) => (
                <button key={n.id} type="button" onClick={() => openNote(n)}
                  className={clsx('block w-full border-b border-ink-100 px-4 py-3 text-left last:border-0 hover:bg-ink-50', !n.is_read && 'bg-brand-50/60')}>
                  <span className="flex items-baseline justify-between gap-3">
                    <span className={clsx('text-sm text-ink-900', !n.is_read && 'font-semibold')}>{tServer(n.title)}</span>
                    <span className="shrink-0 text-[11px] text-ink-400">
                      {ago(n.created_at)}
                    </span>
                  </span>
                  <span className="mt-0.5 block text-xs text-ink-500">{tServer(n.message)}</span>
                </button>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
