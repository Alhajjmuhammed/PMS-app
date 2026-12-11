import { isValidMfaCode, normalizeMfaCode } from '../mfaCode';

describe('mobile MFA codes', () => {
  it('accepts 6-digit codes in OTP mode', () => {
    expect(isValidMfaCode(normalizeMfaCode('123456'))).toBe(true);
    expect(isValidMfaCode(normalizeMfaCode('12345'))).toBe(false);
  });

  it('accepts 8-char alphanumeric backup codes in backup mode, upper-cased', () => {
    const code = normalizeMfaCode('ab12-cd34');
    expect(code).toBe('AB12CD34');
    expect(isValidMfaCode(code, true)).toBe(true);
    expect(isValidMfaCode(code, false)).toBe(false);
  });
});
