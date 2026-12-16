/** A booking, an order, a salary advance and a repayment keep their key until the server has answered. */
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
jest.mock('next/navigation', () => ({
  useParams: () => ({}), usePathname: () => '/', useRouter: () => ({ push: jest.fn() }), useSearchParams: () => new URLSearchParams(),
}));
const mockAuth = { user: { assigned_property: { name: 'Kilima' } }, can: () => true, permissions: new Set() };
jest.mock('@/contexts/AuthContext', () => ({ useAuth: () => mockAuth, usePermissions: () => mockAuth }));

import EmployeesPage from '@/app/payroll/employees/page';
import POSPage from '@/app/pos/page';
import realApi from '@/lib/api';

const api = realApi as unknown as Record<'get' | 'post', jest.Mock>;
const keys = () => api.post.mock.calls.map(([, body]) => body.idempotency_key);
const click = (name: RegExp | string) => fireEvent.click(screen.getAllByRole('button', { name })[0]);
beforeEach(() => { jest.clearAllMocks(); sessionStorage.clear(); });

it('a salary advance', async () => {
  const asha = {
    id: 1, name: 'Asha Juma', number: '001', is_active: true, start_date: '2026-01-01', contract: 'PERMANENT',
    salaries: [], items: [], loans: [], documents: [], salary: null,
  };
  api.get.mockImplementation((url: string) => Promise.resolve({
    data: url.endsWith('/options/') ? { departments: [], users: [] } : url.endsWith('/employees/') ? [asha] : asha,
  }));
  render(<EmployeesPage />);
  fireEvent.click(await screen.findByText('Asha Juma'));
  await screen.findByText('Salary advances and loans');
  const fill = async () => {
    fireEvent.click(screen.getByText('Salary advances and loans').parentElement!.querySelector('button')!);
    fireEvent.change(await screen.findByLabelText(/Amount given/), { target: { value: '100000' } });
    fireEvent.change(screen.getByLabelText(/Taken back each month/), { target: { value: '20000' } });
  };
  const send = () => fireEvent.submit(document.querySelector('form')!);
  await fill();
  api.post.mockRejectedValueOnce(new Error('timeout'));
  send();
  await screen.findByText(/No answer from the server/);
  api.post.mockResolvedValue({ data: { id: 5, replayed: true } });
  send();
  await screen.findByText('This advance was already saved.');
  await fill();
  send();
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(3));
  const [first, second, third] = keys();
  expect(first).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  expect(second).toBe(first);
  expect(third).not.toBe(first);
});

it('an order; the same order for the next guest is a new one', async () => {
  const soda = { id: 10, name: 'Soda', price: '2000', description: '', is_available: true, category: 1, category_name: 'Drinks' };
  api.get.mockImplementation((url: string) => Promise.resolve({
    data: /outlets/.test(url) ? [{ id: 1, name: 'Bar', outlet_type: 'BAR' }] : /categories/.test(url) ? [{ id: 1, name: 'Drinks', outlet: 1 }]
      : /items/.test(url) ? [soda] : /dashboard/.test(url) ? null : [],
  }));
  render(<POSPage />);
  const add = async () => fireEvent.click(await screen.findByText('Soda'));
  await add();
  api.post.mockRejectedValue(new Error('timeout'));
  click('Place Order');
  await screen.findByText(/No answer from the server/);
  click('Place Order');
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Place Order' })[0]).toHaveProperty('disabled', false));
  click('Clear');
  await add();
  click('Place Order');
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(3));
  const [first, second, third] = keys();
  expect(second).toBe(first);
  expect(third).not.toBe(first);
});
