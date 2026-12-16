import { t } from './i18n';

// Backend sends {error: ...} for 401 (bad credentials), 403 (inactive
// property), 429 (rate limited) and 503; DRF validation errors are field maps.
export function loginErrorMessage(err: any): string {
  const status = err?.response?.status;
  const data = err?.response?.data;
  const msg = data?.error ?? data?.detail ?? data?.non_field_errors?.[0];
  if (typeof msg === 'string' && msg) {
    return status === 401 ? t('Incorrect email or password, or the account is inactive.') : t(msg);
  }
  if (status === 429) return t('Too many login attempts. Please try again later.');
  if (!err?.response) return t('Cannot reach the server. Check your connection and try again.');
  if (status >= 500) return t('Something went wrong. Please try again.');   // not a wrong password
  return t('Incorrect email or password, or the account is inactive.');
}
