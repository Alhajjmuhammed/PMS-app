'use client';

/**
 * Renders a page only when the signed-in user is loaded and the route map
 * (lib/routes.ts) allows it - so a page never mounts (and never calls the API)
 * for somebody who may not open it. Unknown routes are denied.
 */
import { Fragment, ReactNode, useEffect } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { useAuth } from '@/contexts/AuthContext';
import { decideRoute } from '@/lib/routes';
import Layout from './Layout';
import NoPermission from './NoPermission';
import { PickPropertyPrompt } from './PropertyPicker';
import { t } from '@/lib/i18n';

function Loading() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink-50">
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-brand-200 border-t-brand-600" aria-label={t('Loading')} />
    </div>
  );
}

export default function RouteGuard({ children }: { children: ReactNode }) {
  const pathname = usePathname() || '/';
  const router = useRouter();
  const { user, loading, permissions, isSystemAdmin, actingProperty } = useAuth();

  const decision = decideRoute(pathname, loading ? null : user, permissions, !isSystemAdmin || !!actingProperty);
  const isPublic = decideRoute(pathname, null, permissions) === 'allow';

  useEffect(() => {
    if (!loading && decision === 'login') router.replace('/login');
  }, [loading, decision, router]);

  if (isPublic) return <>{children}</>;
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
  return <Fragment key={`${actingProperty?.id ?? 'none'}:${own?.currency ?? ''}:${own?.timezone ?? ''}`}>{children}</Fragment>;
}
