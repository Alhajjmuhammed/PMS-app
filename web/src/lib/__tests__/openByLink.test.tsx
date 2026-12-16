import { render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import MaintenancePage from '@/app/maintenance/page';

jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
const mockAuth = { user: { id: 1 }, permissions: new Set(['maintenance.view']), can: (p: string) => p === 'maintenance.view' };
jest.mock('@/contexts/AuthContext', () => ({ useAuth: () => mockAuth, usePermissions: () => mockAuth }));
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock('../api', () => ({ __esModule: true, default: { get: jest.fn() } }));

const tap = { id: 7, request_number: 'MR-7', title: 'Tap drips', description: 'All night', status: 'PENDING', priority: 'LOW', created_at: '2026-12-01T08:00:00Z' };

it('a notification about a request opens that request', async () => {
  window.history.replaceState({}, '', '/maintenance?view=7');
  (api.get as jest.Mock).mockImplementation((url: string) => Promise.resolve({ data: url.endsWith('/requests/7/') ? tap : url.includes('dashboard') ? {} : [] }));
  render(<MaintenancePage />);
  await waitFor(() => expect(screen.getByRole('dialog').textContent).toContain('All night'));
});

it('says when it does not exist any more', async () => {
  window.history.replaceState({}, '', '/maintenance?view=8');
  (api.get as jest.Mock).mockImplementation((url: string) => (url.endsWith('/requests/8/') ? Promise.reject({ response: { status: 404 } }) : Promise.resolve({ data: url.includes('dashboard') ? {} : [] })));
  render(<MaintenancePage />);
  expect(await screen.findByText('Maintenance request not found')).toBeTruthy();
});
