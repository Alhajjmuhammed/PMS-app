/**
 * What saving the Users page's edit form sends (pure, see __tests__/userForm.test.ts).
 */
export interface UserBefore {
  email: string;
  first_name: string;
  last_name: string;
  phone?: string | null;
  role: string;
  is_active: boolean;
  assigned_property: number | { id: number } | null;
  custom_role?: number | null;
}

export interface UserFormValues {
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
  role: string;
  is_active: boolean;
  password: string;
  assigned_property: string | number;
  custom_role: string | number;
}

export interface UserEditPlan {
  /** PATCH /auth/users/<id>/ body (empty: nothing to patch). */
  patch: Record<string, any>;
  /** POST permissions/users/<id>/custom-role/ with this value; undefined = no call. */
  assignCustomRole?: number | null;
}

function propertyId(p: UserBefore['assigned_property']): string {
  if (p === null || p === undefined) return '';
  return String(typeof p === 'number' ? p : (p.id ?? ''));
}

export function userEditPlan(
  before: UserBefore,
  form: UserFormValues,
  opts: { systemAdmin: boolean; canUseCustomRoles: boolean },
): UserEditPlan {
  const patch: Record<string, any> = {};
  (['email', 'first_name', 'last_name', 'phone', 'role', 'is_active'] as const).forEach((k) => {
    const was = (before as any)[k] ?? (k === 'phone' ? '' : undefined);
    if ((form as any)[k] !== was) patch[k] = (form as any)[k];
  });
  if (form.password) patch.password = form.password;
  const customRole = form.custom_role === '' ? null : Number(form.custom_role);
  const moves = opts.systemAdmin && String(form.assigned_property) !== propertyId(before.assigned_property);
  if (moves) {
    patch.assigned_property = form.assigned_property === '' ? null : Number(form.assigned_property);
    // A custom role belongs to one property: moving the account drops it, in the
    // same request (the server clears it as well).
    if (before.custom_role != null || customRole !== null) patch.custom_role = null;
    return { patch };
  }
  if (opts.canUseCustomRoles && customRole !== (before.custom_role ?? null)) {
    return { patch, assignCustomRole: customRole };
  }
  return { patch };
}
