/** Guest emails, staff notifications and booking sites: the screens never claim more than happened. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import GuestEmails from '../../components/GuestEmails';
import NotificationBell, { POLL_MS } from '../../components/NotificationBell';
import ChannelManagerPage from '../../app/channels/page';
import GuestEmailsPage from '../../app/settings/guest-emails/page';
import NotificationsSettingsPage from '../../app/settings/notifications/page';

const mockPush = jest.fn();
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock('../../components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
let mockAuth: any;
jest.mock('../../contexts/AuthContext', () => ({ useAuth: () => mockAuth }));

const httpError = (status: number, data: any = {}) => ({ response: { status, data } });
let answers: Record<string, any>;
let get: jest.SpyInstance;

beforeEach(() => {
  const perms = new Set(['channels.manage', 'property.settings', 'notifications.logs', 'reservations.view']);
  mockAuth = { user: { id: 1, modules: ['notifications'] }, isSystemAdmin: false, actingProperty: null, can: (p: string) => perms.has(p) };
  answers = {};
  get = jest.spyOn(api, 'get').mockImplementation(async (url: string) => {
    if (!(url in answers)) throw httpError(404, { error: `no answer for ${url}` });
    return { data: answers[url] } as any;
  });
});
afterEach(() => { jest.restoreAllMocks(); jest.useRealTimers(); mockPush.mockClear(); });

const RES = '/api/v1/notifications/guest-emails/reservations/7/';
const email = (over = {}) => ({
  id: 1, kind: 'BOOKING_CONFIRMED', kind_display: 'Booking confirmation', status: 'SENT', status_display: 'Sent',
  to_email: 'asha@mail.test', error_message: '', created_at: '2026-12-01T10:00:00Z', sent_at: '2026-12-01T10:01:00Z', ...over,
});

describe('emails of a booking', () => {
  it('shows the log and sends again', async () => {
    answers[RES] = { email_ready: true, email_problem: '', address: 'asha@mail.test', emails: [email()] };
    const post = jest.spyOn(api, 'post').mockResolvedValue({ data: {} } as any);
    render(<GuestEmails reservationId={7} status="CONFIRMED" canSend />);
    expect(await screen.findByText('Booking confirmation')).toBeTruthy();
    fireEvent.click(screen.getByText('Send again'));
    await screen.findByText('The email is on its way.');
    expect(post).toHaveBeenCalledWith(RES);
  });

  it('says why it was not sent', async () => {
    answers[RES] = { email_ready: true, email_problem: '', address: 'a@b.test', emails: [email({ status: 'FAILED', status_display: 'Failed', error_message: 'Mailbox full' })] };
    jest.spyOn(api, 'post').mockRejectedValue(httpError(409, { error: 'Wait a minute before sending again.' }));
    render(<GuestEmails reservationId={7} status="CONFIRMED" canSend />);
    expect(await screen.findByText('Mailbox full')).toBeTruthy();
    fireEvent.click(screen.getByText('Send again'));
    expect(await screen.findByText('Wait a minute before sending again.')).toBeTruthy();
    expect(screen.queryByText('The email is on its way.')).toBeNull();
  });

  it('offers nothing while email is not set up, without an address or without the permission', async () => {
    answers[RES] = { email_ready: false, email_problem: 'Email is not set up on this server.', address: 'a@b.test', emails: [] };
    const first = render(<GuestEmails reservationId={7} status="CONFIRMED" canSend />);
    expect(await screen.findByText('Email is not set up on this server.')).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
    first.unmount();
    answers[RES] = { email_ready: true, email_problem: '', address: '', emails: [] };
    const second = render(<GuestEmails reservationId={7} status="CONFIRMED" canSend />);
    expect(await screen.findByText(/has no email address/)).toBeTruthy();
    expect(screen.queryByRole('button')).toBeNull();
    second.unmount();
    answers[RES] = { email_ready: true, email_problem: '', address: 'a@b.test', emails: [] };
    render(<GuestEmails reservationId={7} status="CONFIRMED" canSend={false} />);
    await screen.findByText(/No email was sent/);
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('guest email settings', () => {
  const URL = '/api/v1/notifications/guest-emails/settings/';
  const settings = { on_confirmed: true, on_changed: true, on_cancelled: true, reminder: false, channel_guests: true, email_ready: false, email_problem: 'Ask Easyfix to set up email.', reply_to: 'info@hotel.test' };

  it('says that nothing goes out, and saves one switch', async () => {
    answers[URL] = settings;
    answers['/api/v1/notifications/emails/'] = { count: 1, next: null, results: [email({ status: 'NOT_SET_UP', status_display: 'Email is not set up', related_object_id: 7 })] };
    const patch = jest.spyOn(api, 'patch').mockResolvedValue({ data: { ...settings, reminder: true } } as any);
    render(<GuestEmailsPage />);
    expect(await screen.findByText('No email goes out at the moment.')).toBeTruthy();
    expect(await screen.findByText('Email is not set up')).toBeTruthy();
    const box = screen.getByRole('checkbox', { name: /Reminder before arrival/ }) as HTMLInputElement;
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    await waitFor(() => expect((screen.getByRole('checkbox', { name: /Reminder before arrival/ }) as HTMLInputElement).checked).toBe(true));
    expect(patch).toHaveBeenCalledWith(URL, { reminder: true });
  });
});

describe('own notification choices', () => {
  const URL = '/api/v1/notifications/preferences/';
  it('are kept on the server', async () => {
    const kinds = (on: boolean) => [{ kind: 'NEW_BOOKING', name: 'New booking', description: 'A booking came in.', on }];
    answers[URL] = { push_ready: false, phones: 0, kinds: kinds(true) };
    const patch = jest.spyOn(api, 'patch').mockResolvedValue({ data: { push_ready: false, phones: 0, kinds: kinds(false) } } as any);
    render(<NotificationsSettingsPage />);
    fireEvent.click(await screen.findByRole('checkbox', { name: /New booking/ }));
    await waitFor(() => expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(false));
    expect(patch).toHaveBeenCalledWith(URL, { kinds: { NEW_BOOKING: false } });
    expect(screen.getByText(/phones are switched off on this server/)).toBeTruthy();
  });
});

describe('bell', () => {
  const note = { id: 3, title: 'New booking', message: 'RES-1', link: '/reservations/7', is_read: false, created_at: '2026-12-01T10:00:00Z' };

  it('counts, opens the booking and marks it read', async () => {
    answers['/api/v1/notifications/unread/'] = { count: 2 };
    answers['/api/v1/notifications/'] = { results: [note] };
    const post = jest.spyOn(api, 'post').mockResolvedValue({ data: {} } as any);
    render(<NotificationBell />);
    fireEvent.click(await screen.findByLabelText('Notifications, 2 unread'));
    fireEvent.click(await screen.findByText('New booking'));
    expect(mockPush).toHaveBeenCalledWith('/reservations/7');
    expect(post).toHaveBeenCalledWith('/api/v1/notifications/3/read/', undefined, { quiet: true });
    expect(screen.getByLabelText('Notifications, 1 unread')).toBeTruthy();
  });

  it('never leaves the site', async () => {
    answers['/api/v1/notifications/unread/'] = { count: 1 };
    answers['/api/v1/notifications/'] = { results: [{ ...note, link: '//evil.test/x' }] };
    jest.spyOn(api, 'post').mockResolvedValue({ data: {} } as any);
    render(<NotificationBell />);
    fireEvent.click(await screen.findByLabelText('Notifications, 1 unread'));
    fireEvent.click(await screen.findByText('New booking'));
    expect(mockPush).not.toHaveBeenCalled();
  });

  it('asks every minute, only while the window is visible', async () => {
    jest.useFakeTimers();
    answers['/api/v1/notifications/unread/'] = { count: 0 };
    render(<NotificationBell />);
    await act(async () => { await jest.advanceTimersByTimeAsync(POLL_MS); });
    expect(get).toHaveBeenCalledTimes(2);
    jest.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    await act(async () => { await jest.advanceTimersByTimeAsync(POLL_MS * 3); });
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('is not there for the system admin or with the module off', () => {
    mockAuth = { ...mockAuth, isSystemAdmin: true };
    expect(render(<NotificationBell />).container.innerHTML).toBe('');
    mockAuth = { ...mockAuth, isSystemAdmin: false, user: { id: 1, modules: ['rooms'] } };
    expect(render(<NotificationBell />).container.innerHTML).toBe('');
    expect(get).not.toHaveBeenCalled();
  });
});

describe('booking sites', () => {
  const site = { id: 5, channel: 1, channel_name: 'Booking.com', channel_type: 'OTA', property_code: 'H1', is_active: true, last_sync: null, commission_percent: '15.00', reservations_count: 4, room_mappings_count: 2, sending_connected: false, incoming_ready: false };
  const fill = (sites: any[], logs: any[] = []) => {
    answers['/api/v1/channels/property-channels/'] = { results: sites };
    answers['/api/v1/channels/sync-logs/'] = { results: logs };
    answers['/api/v1/channels/dashboard/'] = { needs_attention: 1 };
  };

  it('says plainly that nothing is sent', async () => {
    fill([site], [{ id: 1, channel_name: 'Booking.com', type_display: 'Rates', status: 'not_connected', status_display: 'Not connected', message: 'Not sent.', created_at: '2026-12-01T10:00:00Z' }]);
    render(<ChannelManagerPage />);
    expect(await screen.findByText('Rooms and prices are NOT sent to booking sites.')).toBeTruthy();
    expect(screen.getByText(/staff must also change it by hand/)).toBeTruthy();
    expect(screen.getByText('Not sent: change them by hand')).toBeTruthy();
    expect(screen.getByText('Cannot come in: no key set')).toBeTruthy();
    expect(await screen.findByText('Not connected')).toBeTruthy();
    expect(screen.queryByText('Send now')).toBeNull();
    expect(document.body.textContent).not.toMatch(/synced|Sync Now/i);
  });

  it('a refused sending is shown as refused', async () => {
    fill([{ ...site, sending_connected: true }]);
    jest.spyOn(api, 'post').mockRejectedValue(httpError(409, { success: false, error: 'Unknown room code' }));
    render(<ChannelManagerPage />);
    fireEvent.click(await screen.findByText('Send now'));
    expect(await screen.findByText('Unknown room code')).toBeTruthy();
    expect(screen.queryByText(/NOT sent/)).toBeNull();
  });
});
