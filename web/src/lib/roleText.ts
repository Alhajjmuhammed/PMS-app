import { t, tCode } from './i18n';

/** The role of a person in words: the hotel's own role, else the built-in one. */
export const roleText = (user?: { role?: string; custom_role?: { name: string } | null } | null): string => {
  if (user?.custom_role?.name) return t(user.custom_role.name);
  return user?.role === 'ADMIN' ? t('Owner (Admin)') : tCode(user?.role);
};
