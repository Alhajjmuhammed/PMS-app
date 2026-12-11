import * as SecureStore from 'expo-secure-store';
import { AxiosError } from 'axios';
import api from '../api';
import { authEvents } from '../../utils/authEvents';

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
