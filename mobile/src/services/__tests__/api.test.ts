import * as SecureStore from 'expo-secure-store';
import { AxiosError } from 'axios';
import api from '../api';
import { authEvents } from '../../utils/authEvents';
import { setActingPropertyId } from '../../utils/actingProperty';

const originalAdapter = (api.defaults as any).adapter;

const respondWith = (status: number, data: any) => {
  (api.defaults as any).adapter = async (config: any) => {
    const response = { status, data, statusText: '', headers: {}, config };
    throw new AxiosError('fail', String(status), config, null, response as any);
  };
};

describe('api 401 handling', () => {
  let unauthorized: jest.Mock;

  beforeEach(() => {
    unauthorized = jest.fn();
    authEvents.onUnauthorized(unauthorized);
    (SecureStore.getItemAsync as jest.Mock).mockResolvedValue('stored-token');
    (SecureStore.deleteItemAsync as jest.Mock).mockResolvedValue(undefined);
  });

  afterEach(() => {
    (api.defaults as any).adapter = originalAdapter;
    jest.clearAllMocks();
  });

  it('a wrong MFA code does not log out (keeps mfaPending) and surfaces the error', async () => {
    respondWith(401, { error: 'Invalid verification code' });
    await expect(api.post('/auth/mfa/verify/', {})).rejects.toMatchObject({
      statusCode: 401,
      message: 'Invalid verification code',
    });
    expect(unauthorized).not.toHaveBeenCalled();
    expect(SecureStore.deleteItemAsync).not.toHaveBeenCalled();
  });

  it('a 401 on an authenticated request logs out', async () => {
    respondWith(401, { detail: 'Invalid token.' });
    await expect(api.get('/rooms/')).rejects.toMatchObject({ statusCode: 401 });
    expect(unauthorized).toHaveBeenCalled();
    expect(SecureStore.deleteItemAsync).toHaveBeenCalled();
  });

  it('parallel 401s all reject (none left pending, no refresh call)', async () => {
    const calls: string[] = [];
    (api.defaults as any).adapter = async (config: any) => {
      calls.push(config.url);
      const response = { status: 401, data: { detail: 'Invalid token.' }, statusText: '', headers: {}, config };
      throw new AxiosError('fail', '401', config, null, response as any);
    };
    const results = await Promise.allSettled([api.get('/rooms/'), api.get('/guests/'), api.get('/reservations/')]);
    expect(results.map((r) => r.status)).toEqual(['rejected', 'rejected', 'rejected']);
    expect(calls.some((u) => u.includes('token/refresh'))).toBe(false);
    expect(calls).toHaveLength(3);
  });

  it('a network error does not log out', async () => {
    (api.defaults as any).adapter = async (config: any) => {
      throw new AxiosError('Network Error', 'ERR_NETWORK', config, null, undefined);
    };
    await expect(api.get('/auth/me/')).rejects.toBeTruthy();
    expect(unauthorized).not.toHaveBeenCalled();
  });
});

describe('api 403 handling', () => {
  let unauthorized: jest.Mock;

  beforeEach(() => {
    unauthorized = jest.fn();
    authEvents.onUnauthorized(unauthorized);
    (SecureStore.getItemAsync as jest.Mock).mockResolvedValue('stored-token');
    (SecureStore.deleteItemAsync as jest.Mock).mockResolvedValue(undefined);
  });

  afterEach(() => {
    (api.defaults as any).adapter = originalAdapter;
    jest.clearAllMocks();
  });

  it('a 403 never logs out and carries the server detail and permission', async () => {
    respondWith(403, {
      detail: 'You do not have permission to cancel reservations.',
      code: 'permission_denied',
      permission: 'reservations.cancel',
    });
    await expect(api.post('/reservations/1/cancel/', {})).rejects.toMatchObject({
      statusCode: 403,
      message: 'You do not have permission to cancel reservations.',
      code: 'permission_denied',
      permission: 'reservations.cancel',
    });
    expect(unauthorized).not.toHaveBeenCalled();
    expect(SecureStore.deleteItemAsync).not.toHaveBeenCalled();
  });

  it('a 403 prefers detail over other fields', async () => {
    respondWith(403, { detail: 'Not allowed here.', error: 'other' });
    await expect(api.get('/rooms/')).rejects.toMatchObject({ message: 'Not allowed here.' });
  });

  it('a 403 without a body still has a message', async () => {
    respondWith(403, '');
    await expect(api.get('/rooms/')).rejects.toMatchObject({
      statusCode: 403,
      message: 'You do not have permission to do this.',
    });
  });
});

describe('system admin property selection', () => {
  afterEach(async () => {
    (api.defaults as any).adapter = originalAdapter;
    await setActingPropertyId(null);
    jest.clearAllMocks();
  });

  const capture = () => {
    const seen: any[] = [];
    (api.defaults as any).adapter = async (config: any) => {
      seen.push(config.headers);
      return { status: 200, data: {}, statusText: '', headers: {}, config };
    };
    return seen;
  };

  it('sends X-Property-Id once a property is chosen', async () => {
    (SecureStore.getItemAsync as jest.Mock).mockResolvedValue('stored-token');
    const seen = capture();
    await setActingPropertyId(4);
    await api.get('/rooms/');
    expect(seen[0]['X-Property-Id']).toBe('4');
    expect(SecureStore.setItemAsync).toHaveBeenCalledWith('pms_acting_property', '4');
  });

  it('sends no header without a choice', async () => {
    (SecureStore.getItemAsync as jest.Mock).mockResolvedValue('stored-token');
    const seen = capture();
    await setActingPropertyId(null);
    await api.get('/rooms/');
    expect(seen[0]['X-Property-Id']).toBeUndefined();
  });
});

describe('no answer from the server', () => {
  const { formatErrorMessage: text } = require('../api');
  const { isUnreachable } = require('../../utils/reachable');

  it('is said in words, not as "Network Error" or a status code', () => {
    const words = 'Cannot reach the server. Check your connection and try again.';
    expect(text({ message: 'Network Error' })).toBe(words);
    expect(text({ message: 'timeout of 30000ms exceeded' })).toBe(words);
    expect(text({ message: 'Request failed with status code 502', response: { status: 502, data: '<html>Bad gateway</html>' } })).toBe(words);
    expect(text({ message: 'Request failed with status code 500', response: { status: 500, data: '<html></html>' } })).toBe('An unexpected error occurred');
    expect(text({ response: { status: 503, data: { detail: 'Closed for repairs' } } })).toBe('Closed for repairs');
  });

  it('counts as offline only when the server itself did not answer', () => {
    expect([undefined, 502, 503, 504].every(isUnreachable)).toBe(true);
    expect([200, 400, 401, 403, 404, 500].some(isUnreachable)).toBe(false);
  });
});
