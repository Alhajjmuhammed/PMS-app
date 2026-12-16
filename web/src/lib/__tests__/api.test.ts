import { setActingProperty } from '../actingProperty';
import { AxiosError } from 'axios';
import api, { isAuthEndpoint, shouldHandleUnauthorized } from '../api';

describe('isAuthEndpoint / shouldHandleUnauthorized', () => {
  it('recognises auth endpoints', () => {
    expect(isAuthEndpoint('/api/v1/auth/login/')).toBe(true);
    expect(isAuthEndpoint('/api/v1/auth/mfa/verify/')).toBe(true);
    expect(isAuthEndpoint('/api/v1/accounts/password-reset/confirm/')).toBe(true);
    expect(isAuthEndpoint('/api/v1/reservations/')).toBe(false);
    expect(isAuthEndpoint(undefined)).toBe(false);
  });

  it('only ends the session for a 401 on an authenticated, non-auth request', () => {
    expect(shouldHandleUnauthorized(401, '/api/v1/reservations/', true)).toBe(true);
    expect(shouldHandleUnauthorized(401, '/api/v1/auth/login/', true)).toBe(false);
    expect(shouldHandleUnauthorized(401, '/api/v1/auth/mfa/verify/', false)).toBe(false);
    expect(shouldHandleUnauthorized(401, '/api/v1/reservations/', false)).toBe(false);
    expect(shouldHandleUnauthorized(403, '/api/v1/reservations/', true)).toBe(false);
  });
});

describe('401 interceptor', () => {
  const client: any = (api as any).client;
  const originalAdapter = client.defaults.adapter;

  const respondWith = (status: number, data: any) => {
    client.defaults.adapter = async (config: any) => {
      const response = { status, data, statusText: '', headers: {}, config };
      throw new AxiosError('fail', String(status), config, null, response as any);
    };
  };

  afterEach(() => {
    client.defaults.adapter = originalAdapter;
    localStorage.clear();
  });

  it('keeps the token and passes the error through for a failed login', async () => {
    localStorage.setItem('access_token', 'old');
    respondWith(401, { error: 'Invalid credentials' });
    await expect(api.post('/api/v1/auth/login/', {})).rejects.toMatchObject({
      response: { data: { error: 'Invalid credentials' } },
    });
    expect(localStorage.getItem('access_token')).toBe('old');
  });

  it('does not clear tokens on a wrong MFA code', async () => {
    respondWith(401, { error: 'Invalid verification code' });
    await expect(api.post('/api/v1/auth/mfa/verify/', {})).rejects.toBeTruthy();
    expect(localStorage.getItem('access_token')).toBeNull();
  });

  it('clears the token when an authenticated request gets 401', async () => {
    localStorage.setItem('access_token', 'expired');
    respondWith(401, { detail: 'Token has expired' });
    await expect(api.post('/api/v1/reservations/create/', {})).rejects.toBeTruthy();
    expect(localStorage.getItem('access_token')).toBeNull();
  });
});

describe('403 and the acting property', () => {
  const client: any = (api as any).client;
  const originalAdapter = client.defaults.adapter;
  afterEach(() => {
    client.defaults.adapter = originalAdapter;
    localStorage.clear();
  });

  it('announces the server message on 403 and keeps the session', async () => {
    localStorage.setItem('access_token', 'tok');
    client.defaults.adapter = async (config: any) => {
      const response = {
        status: 403, data: { detail: 'No rooms.edit', code: 'permission_denied', permission: 'rooms.edit' },
        statusText: '', headers: {}, config,
      };
      throw new AxiosError('fail', '403', config, null, response as any);
    };
    const seen: any[] = [];
    const onNotice = (e: Event) => seen.push((e as CustomEvent).detail);
    window.addEventListener('pms:api-notice', onNotice);
    await expect(api.patch('/api/v1/rooms/1/', {})).rejects.toBeTruthy();
    window.removeEventListener('pms:api-notice', onNotice);
    expect(seen).toEqual([{ message: 'No rooms.edit', status: 403, permission: 'rooms.edit' }]);
    expect(localStorage.getItem('access_token')).toBe('tok');
  });

  it('sends X-Property-Id when a property is chosen, unless the request asks without it', async () => {
    localStorage.setItem('access_token', 'tok');
    setActingProperty({ id: 7, name: 'H' });
    const sent: any[] = [];
    client.defaults.adapter = async (config: any) => {
      sent.push(config.headers['X-Property-Id']);
      return { status: 200, data: {}, statusText: '', headers: {}, config };
    };
    await api.post('/api/v1/rooms/create/', {});
    await api.get('/api/v1/properties/', { headers: { 'X-Property-Id': '' } });
    expect(sent[0]).toBe('7');
    expect(sent[1]).toBeUndefined();
  });
});
