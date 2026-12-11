/**
 * MFA login codes: a 6-digit one-time code (TOTP / email / SMS) or an
 * 8-character A-Z0-9 backup code (backend apps/accounts/mfa_utils.py).
 */
export const MFA_CODE_MAX_LENGTH = 8;

/** Strip spaces/dashes and other separators, upper-case, cap length. */
export function normalizeMfaCode(input: string): string {
  return (input || '')
    .replace(/[^0-9a-zA-Z]/g, '')
    .toUpperCase()
    .slice(0, MFA_CODE_MAX_LENGTH);
}

export function isValidMfaCode(code: string, backup = false): boolean {
  return backup ? /^[A-Z0-9]{8}$/.test(code) : /^\d{6}$/.test(code);
}
