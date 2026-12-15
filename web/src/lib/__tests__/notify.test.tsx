/** Guest emails, staff notifications and booking sites: the screens never claim more than happened. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import api from '../api';
import GuestEmails from '../../components/GuestEmails';
import NotificationBell, { POLL_MS } from '../../components/NotificationBell';
import ChannelManagerPage from '../../app/channels/page';
import BookingSiteSetup from '../../components/BookingSiteSetup';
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

describe('setting up a booking site', () => {
  const C = '/api/v1/channels/';
  const site = { id: 5, channel_name: 'Booking.com', incoming_key_set: true, is_active: true };
  beforeEach(() => {
    answers[`${C}link-choices/`] = {
      room_types: [{ id: 1, name: 'Deluxe', code: 'DLX' }, { id: 2, name: 'Suite', code: 'STE' }],
      rate_plans: [{ id: 9, name: 'Best rate', code: 'BAR' }],
    };
    answers[`${C}room-mappings/`] = { results: [{ id: 3, room_type: 1, room_type_name: 'Deluxe', channel_room_code: 'D-1', channel_room_name: 'D-1', is_active: true }] };
    answers[`${C}rate-mappings/`] = { results: [] };
  });

  it('links what is not linked yet and shows a refusal', async () => {
    const post = jest.spyOn(api, 'post').mockRejectedValueOnce(httpError(400, { channel_room_code: ['The code D-1 is linked already on this site.'] }))
      .mockResolvedValue({ data: {} } as any);
    render(<BookingSiteSetup site={site} onClose={() => undefined} />);
    expect(await screen.findByText('Bookings for these cannot come in: Suite')).toBeTruthy();
    fireEvent.click(screen.getByText('Link a room type'));
    expect(screen.queryByText('Deluxe (DLX)')).toBeNull();
    fireEvent.change(screen.getByLabelText('Your room type *'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Its code on the site *'), { target: { value: ' D-1 ' } });
    fireEvent.click(screen.getByText('Save link'));
    expect(await screen.findByText(/linked already on this site/)).toBeTruthy();
    expect(post).toHaveBeenCalledWith(`${C}room-mappings/`, { property_channel: 5, room_type: 2, channel_room_code: 'D-1', channel_room_name: 'D-1' });
    fireEvent.click(screen.getByText('Save link'));
    await waitFor(() => expect(screen.queryByText('Save link')).toBeNull());
  });

  it('changes and removes a link', async () => {
    const patch = jest.spyOn(api, 'patch').mockResolvedValue({ data: {} } as any);
    const del = jest.spyOn(api, 'delete').mockResolvedValue({ data: {} } as any);
    render(<BookingSiteSetup site={site} onClose={() => undefined} />);
    fireEvent.click(await screen.findByLabelText('Edit the link of Deluxe'));
    fireEvent.change(screen.getByLabelText('Its code on the site *'), { target: { value: 'D-2' } });
    fireEvent.click(screen.getByText('Save link'));
    await waitFor(() => expect(patch).toHaveBeenCalledWith(`${C}room-mappings/3/`, { channel_room_code: 'D-2', channel_room_name: 'D-2' }));
    fireEvent.click(await screen.findByLabelText('Remove the link of Deluxe'));
    expect(del).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByText('Remove').pop()!);
    await waitFor(() => expect(del).toHaveBeenCalledWith(`${C}room-mappings/3/`));
  });

  it('asks before replacing a key and forgets it when closed', async () => {
    const post = jest.spyOn(api, 'post').mockResolvedValue({ data: { secret: 'k-123', path: `${C}webhook/5/`, signature_header: 'X-Booking-Signature' } } as any);
    const { unmount } = render(<BookingSiteSetup site={site} onClose={() => undefined} />);
    fireEvent.click(screen.getByText('Make a new key'));
    expect(screen.getByText(/The old key stops working at once/)).toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByText('Make a new key').pop()!);
    expect(await screen.findByDisplayValue('k-123')).toBeTruthy();
    expect(screen.getByText(/channels\/webhook\/5\//)).toBeTruthy();
    expect(screen.getByText('X-Booking-Signature')).toBeTruthy();
    unmount();
    render(<BookingSiteSetup site={site} onClose={() => undefined} />);
    await screen.findByText('Deluxe');
    expect(screen.queryByDisplayValue('k-123')).toBeNull();
    expect(JSON.stringify({ ...window.localStorage, ...window.sessionStorage })).not.toContain('k-123');
  });

  it('is offered only to people who may manage the sites', async () => {
    answers[`${C}property-channels/`] = { results: [{ ...site, channel: 1, channel_type: 'OTA', commission_percent: '0' }] };
    answers[`${C}sync-logs/`] = { results: [] };
    answers[`${C}dashboard/`] = {};
    const { unmount } = render(<ChannelManagerPage />);
    expect(await screen.findByText('Set up')).toBeTruthy();
    unmount();
    mockAuth.can = () => false;
    render(<ChannelManagerPage />);
    await screen.findByText('Booking.com');
    expect(screen.queryByText('Set up')).toBeNull();
  });
});
