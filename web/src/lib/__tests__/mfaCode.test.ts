import { isValidMfaCode, normalizeMfaCode, readMfaToken, storeMfaToken, clearMfaToken } from '../mfaCode';

describe('MFA code input', () => {
  it('accepts 6-digit one-time codes', () => {
    expect(isValidMfaCode(normalizeMfaCode('123456'))).toBe(true);
  });

  it('accepts 8-character alphanumeric backup codes (old input stripped letters and capped at 6)', () => {
    const code = normalizeMfaCode('ab12cd34');
    expect(code).toBe('AB12CD34');
    expect(isValidMfaCode(code)).toBe(true);
  });

  it('strips separators from pasted backup codes', () => {
    expect(normalizeMfaCode('AB12-CD34')).toBe('AB12CD34');
    expect(normalizeMfaCode(' ab12 cd34 ')).toBe('AB12CD34');
  });

  it('rejects incomplete or malformed codes', () => {
    expect(isValidMfaCode('12345')).toBe(false);
    expect(isValidMfaCode('1234567')).toBe(false);
    expect(isValidMfaCode('ABC123')).toBe(false);
    expect(isValidMfaCode('')).toBe(false);
  });

  it('caps input at 8 characters', () => {
    expect(normalizeMfaCode('ABCDEFGHIJ')).toBe('ABCDEFGH');
  });
});

describe('MFA token hand-off', () => {
  afterEach(() => window.sessionStorage.clear());

  it('prefers sessionStorage over the URL query', () => {
    storeMfaToken('from-storage');
    expect(readMfaToken('from-query')).toBe('from-storage');
  });

  it('falls back to the query parameter for old links', () => {
    expect(readMfaToken('from-query')).toBe('from-query');
    expect(readMfaToken(null)).toBe('');
  });

  it('clears the stored token', () => {
    storeMfaToken('x');
    clearMfaToken();
    expect(readMfaToken()).toBe('');
  });
});
