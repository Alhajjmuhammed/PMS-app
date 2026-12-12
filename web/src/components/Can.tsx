'use client';

import { ReactNode } from 'react';
import { usePermissions } from '@/contexts/AuthContext';

/**
 * Render children only when the user has the permission (`perm`) or any of
 * `any`. <Can perm="rooms.edit"><button>Edit</button></Can>
 */
export default function Can({
  perm, any, children, fallback = null,
}: {
  perm?: string;
  any?: string[];
  children: ReactNode;
  fallback?: ReactNode;
}) {
  const { can, canAny } = usePermissions();
  const ok = (perm ? can(perm) : true) && (any ? canAny(...any) : true);
  return <>{ok ? children : fallback}</>;
}
