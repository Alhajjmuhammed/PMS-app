import React from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import { AxiosError } from 'axios';
import api from '@/lib/api';
import { AuthProvider, useAuth } from '../AuthContext';

const client: any = (api as any).client;
const originalAdapter = client.defaults.adapter;

function Who() {
  const { user, loading } = useAuth();
  if (loading) return <p>loading</p>;
  return <p>{user ? `user:${user.email}` : 'signed out'}</p>;
}

afterEach(() => {
  client.defaults.adapter = originalAdapter;
  localStorage.clear();
});

it('W4: a deleted chosen property (400 bad_property) is dropped and /auth/me retried, not a sign-out', async () => {
  localStorage.setItem('access_token', 'tok');
  localStorage.setItem('acting_property', JSON.stringify({ id: 99, name: 'Gone' }));
  const headers: any[] = [];
  client.defaults.adapter = async (config: any) => {
    const h = config.headers['X-Property-Id'];
    headers.push(h);
    if (h) {
      const response = { status: 400, data: { detail: 'Unknown property.', code: 'bad_property' }, statusText: '', headers: {}, config };
      throw new AxiosError('fail', '400', config, null, response as any);
    }
    return { status: 200, data: { id: 1, email: 'root@x', is_superuser: true, permissions: [] }, statusText: '', headers: {}, config };
  };
  render(<AuthProvider><Who /></AuthProvider>);
  await waitFor(() => expect(screen.getByText('user:root@x')).toBeInTheDocument());
  expect(headers).toEqual(['99', undefined]);
  expect(localStorage.getItem('acting_property')).toBeNull();
  expect(localStorage.getItem('access_token')).toBe('tok');
});
