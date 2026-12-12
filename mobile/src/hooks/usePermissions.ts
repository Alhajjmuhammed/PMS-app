/**
 * usePermissions - what the signed-in user may do, for components.
 *
 *   const { can, canAny } = usePermissions();
 *   {can('reservations.cancel') && <Button ...>Cancel</Button>}
 *
 * Decisions come only from the server's permission codes (role defaults when an
 * old server sends none); see utils/permissions.ts.
 */
import { useMemo } from 'react';
import { useAuth } from '../contexts/AuthContext';
import {
  can as canFor,
  canAny as canAnyFor,
  canAccessScreen as canAccessScreenFor,
  canDo as canDoFor,
  effectivePermissions,
  isSystemAdmin,
} from '../utils/permissions';

export interface Permissions {
  /** The user's permission codes. */
  permissions: ReadonlySet<string>;
  can: (code: string) => boolean;
  canAny: (codes: readonly string[]) => boolean;
  canAccessScreen: (screenName: string) => boolean;
  /** A button that calls the server (utils/permissions.ts ACTION_PERMS). */
  canDo: (action: string) => boolean;
  /** Platform admin (superuser): may pick the property he works on. */
  isSystemAdmin: boolean;
}

export function usePermissions(): Permissions {
  const { user } = useAuth();

  return useMemo(() => ({
    permissions: effectivePermissions(user),
    can: (code: string) => canFor(user, code),
    canAny: (codes: readonly string[]) => canAnyFor(user, codes),
    canAccessScreen: (screenName: string) => canAccessScreenFor(user, screenName),
    canDo: (action: string) => canDoFor(user, action),
    isSystemAdmin: isSystemAdmin(user),
  }), [user]);
}
