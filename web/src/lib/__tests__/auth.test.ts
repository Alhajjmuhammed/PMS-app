import api from '../api';
import { authService } from '../auth';

describe('authService.logout', () => {
  const client: any = (api as any).client;
  const originalAdapter = client.defaults.adapter;

  afterEach(() => {
    client.defaults.adapter = originalAdapter;
    localStorage.clear();
  });

  it('revokes the token server-side before clearing it locally', async () => {
    localStorage.setItem('access_token', 'tok');
    const calls: { url: string; method: string; auth: string; tokenAtCall: string | null }[] = [];
    client.defaults.adapter = async (config: any) => {
      calls.push({
        url: config.url,
        method: config.method,
        auth: config.headers?.Authorization,
        tokenAtCall: localStorage.getItem('access_token'),
      });
      return { status: 200, data: {}, statusText: 'OK', headers: {}, config };
    };
    await authService.logout();
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe('/api/v1/auth/logout/');
    expect(calls[0].method).toBe('post');
    expect(calls[0].auth).toBe('Token tok');
    expect(calls[0].tokenAtCall).toBe('tok');
    expect(localStorage.getItem('access_token')).toBeNull();
  });

  it('still clears the token locally when the server call fails', async () => {
    localStorage.setItem('access_token', 'tok');
    client.defaults.adapter = async () => { throw new Error('Network Error'); };
    await authService.logout();
    expect(localStorage.getItem('access_token')).toBeNull();
  });
});
