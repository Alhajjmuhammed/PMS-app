'use client';

/**
 * Renders a page only when the signed-in user is loaded and the route map
 * (lib/routes.ts) allows it - so a page never mounts (and never calls the API)
 * for somebody who may not open it. Unknown routes are denied.
 */
import { Fragment, ReactNode, useEffect, useState } from 'react';
import { ExclamationTriangleIcon } from '@heroicons/react/24/outline';
import { usePathname, useRouter } from 'next/navigation';
import { useAuth } from '@/contexts/AuthContext';
import { decideRoute } from '@/lib/routes';
import Layout from './Layout';
import NoPermission from './NoPermission';
import { btnPrimary, btnSecondary } from './ui';
import { PickPropertyPrompt } from './PropertyPicker';
import { t } from '@/lib/i18n';
import { useLoadTries } from '@/lib/loadFailures';

function Loading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink-50">
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-brand-200 border-t-brand-600" aria-label={t('Loading')} />
    </div>
  );
}

/** Signed in, but the account cannot be read: no connection, or the server is down. */
function Unreachable({ text }: { text: string }) {
  const { refreshUser, logout } = useAuth();
  const [busy, setBusy] = useState(false);
  const retry = async () => {
    setBusy(true);
    await refreshUser();
    setBusy(false);
  };
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink-50 p-4">
      <div role="alert" className="w-full max-w-sm rounded-2xl border border-slate-100 bg-white p-6 text-center shadow-sm">
        <ExclamationTriangleIcon className="mx-auto mb-3 h-10 w-10 text-amber-500" />
        <p className="text-sm text-slate-700">{text}</p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <button type="button" onClick={logout} className={btnSecondary}>{t('Sign out')}</button>
          <button type="button" onClick={retry} disabled={busy} className={btnPrimary}>{busy ? t('Loading…') : t('Try again')}</button>
        </div>
      </div>
    </div>
  );
}

export default function RouteGuard({ children }: { children: ReactNode }) {
  const pathname = usePathname() || '/';
  const router = useRouter();
  const { user, loading, problem, permissions, isSystemAdmin, actingProperty } = useAuth();
  const tries = useLoadTries();

  const decision = decideRoute(pathname, loading ? null : user, permissions, !isSystemAdmin || !!actingProperty);
  const isPublic = decideRoute(pathname, null, permissions) === 'allow';

  useEffect(() => {
    if (!loading && decision === 'login' && !problem) router.replace('/login');
  }, [loading, decision, problem, router]);

  if (isPublic) return <>{children}</>;
  if (!loading && !user && problem) return <Unreachable text={problem} />;
  if (loading || decision === 'login') return <Loading />;
  if (decision === 'deny') {
    return (
      <Layout title={t('No permission')}>
        <NoPermission />
      </Layout>
    );
  }
  if (decision === 'pick-property') {
    return (
      <Layout title={t('Choose a property')}>
        <PickPropertyPrompt />
      </Layout>
    );
  }
  // A new property choice remounts the page so it loads that property's data, and
  // again if /auth/me then says the property has another currency or time zone.
  const own = isSystemAdmin ? user?.assigned_property : null;
  return <Fragment key={`${actingProperty?.id ?? 'none'}:${own?.currency ?? ''}:${own?.timezone ?? ''}:${tries}`}>{children}</Fragment>;
}
