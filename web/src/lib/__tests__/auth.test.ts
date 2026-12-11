import api from '../api';
import { authService } from '../auth';

describe('authService.logout', () => {
  const client: any = (api as any).client;
  const originalAdapter = client.defaults.adapter;

  afterEach(() => {
    client.defaults.adapter = originalAdapter;
    localStorage.clear();
  });

  // The backend has one token per user, shared by the mobile app and other
  // browsers. Web logout must not revoke it, or the same account is logged
  // out on every device.
  it('clears the token locally without revoking it on the server', async () => {
    localStorage.setItem('access_token', 'tok');
    const calls: string[] = [];
    client.defaults.adapter = async (config: any) => {
      calls.push(config.url);
      return { status: 200, data: {}, statusText: 'OK', headers: {}, config };
    };
    await authService.logout();
    expect(calls).toHaveLength(0);
    expect(localStorage.getItem('access_token')).toBeNull();
  });
});
