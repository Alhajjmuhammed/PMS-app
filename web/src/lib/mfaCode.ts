/**
 * MFA login codes: either a 6-digit one-time code (TOTP / email / SMS) or an
 * 8-character A-Z0-9 backup code (see backend apps/accounts/mfa_utils.py
 * generate_backup_codes). Backup codes are matched upper-case by the backend.
 */
export const MFA_CODE_MAX_LENGTH = 8;

/** Strip spaces/dashes and anything not alphanumeric, upper-case, cap length. */
export function normalizeMfaCode(input: string): string {
  return (input || '')
    .replace(/[^0-9a-zA-Z]/g, '')
    .toUpperCase()
    .slice(0, MFA_CODE_MAX_LENGTH);
}

export function isOtpCode(code: string): boolean {
  return /^\d{6}$/.test(code);
}

export function isBackupCode(code: string): boolean {
  return /^[A-Z0-9]{8}$/.test(code);
}

/** True when the (normalized) code can be submitted. */
export function isValidMfaCode(code: string): boolean {
  return isOtpCode(code) || isBackupCode(code);
}

/*
 * The temporary mfa_token from the login step is handed to /login/mfa via
 * sessionStorage (per-tab, not kept in history / logs / Referer like a URL
 * query parameter). The query parameter is still read as a fallback for
 * links created by older builds.
 */
const MFA_TOKEN_KEY = 'pms_mfa_token';

export function storeMfaToken(token: string): void {
  try {
    if (typeof window !== 'undefined') window.sessionStorage.setItem(MFA_TOKEN_KEY, token);
  } catch {
    // sessionStorage unavailable (private mode quota etc.)
  }
}

export function readMfaToken(queryFallback?: string | null): string {
  try {
    if (typeof window !== 'undefined') {
      const stored = window.sessionStorage.getItem(MFA_TOKEN_KEY);
      if (stored) return stored;
    }
  } catch {
    // ignore
  }
  return queryFallback || '';
}

export function clearMfaToken(): void {
  try {
    if (typeof window !== 'undefined') window.sessionStorage.removeItem(MFA_TOKEN_KEY);
  } catch {
    // ignore
  }
}
