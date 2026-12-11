import { isAuthEndpoint, isSessionInvalidError, shouldHandleUnauthorized } from '../authEndpoints';

describe('auth endpoint 401 handling', () => {
  it('does not treat a wrong MFA code as an expired session', () => {
    expect(isAuthEndpoint('/auth/mfa/verify/')).toBe(true);
    expect(shouldHandleUnauthorized(401, '/auth/mfa/verify/', false)).toBe(false);
    expect(shouldHandleUnauthorized(401, '/auth/login/', true)).toBe(false);
  });

  it('ends the session on a 401 for an authenticated request', () => {
    expect(shouldHandleUnauthorized(401, '/rooms/', true)).toBe(true);
    expect(shouldHandleUnauthorized(500, '/rooms/', true)).toBe(false);
    expect(shouldHandleUnauthorized(401, '/rooms/', false)).toBe(false);
  });
});

describe('isSessionInvalidError (startup profile check)', () => {
  it('only a 401 invalidates the stored session', () => {
    expect(isSessionInvalidError({ statusCode: 401 })).toBe(true);
    expect(isSessionInvalidError({ response: { status: 401 } })).toBe(true);
  });

  it('offline / timeout / 5xx keep the session', () => {
    expect(isSessionInvalidError({ message: 'Network Error' })).toBe(false);
    expect(isSessionInvalidError({ code: 'ECONNABORTED', message: 'timeout' })).toBe(false);
    expect(isSessionInvalidError({ statusCode: 502 })).toBe(false);
    expect(isSessionInvalidError({ statusCode: 500 })).toBe(false);
  });
});
