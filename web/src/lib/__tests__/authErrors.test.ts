import { loginErrorMessage } from '../authErrors';

const err = (status: number, data: any) => ({ response: { status, data } });

describe('loginErrorMessage', () => {
  it('reads the backend {error} field (old code only read detail)', () => {
    expect(loginErrorMessage(err(403, { error: 'Your property is inactive. Please contact the administrator.' })))
      .toBe('Your property is inactive. Please contact the administrator.');
    expect(loginErrorMessage(err(429, { error: 'Too many login attempts. Please try again later.' })))
      .toBe('Too many login attempts. Please try again later.');
  });

  it('shows a friendly message for bad credentials', () => {
    expect(loginErrorMessage(err(401, { error: 'Invalid credentials' })))
      .toBe('Incorrect email or password, or the account is inactive.');
  });

  it('still supports {detail}', () => {
    expect(loginErrorMessage(err(429, { detail: 'Request was throttled.' }))).toBe('Request was throttled.');
  });

  it('a server that is broken is not a wrong password', () => {
    expect(loginErrorMessage(err(502, '<html>bad gateway</html>'))).toBe('Something went wrong. Please try again.');
  });

  it('handles network errors', () => {
    expect(loginErrorMessage(new Error('Network Error'))).toMatch(/Cannot reach the server/);
  });
});
