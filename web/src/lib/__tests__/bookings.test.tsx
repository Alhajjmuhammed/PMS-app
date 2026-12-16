/** Several rooms in one booking: the form, the booking page, paying, cancelling, groups. */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import api from '../api';
import BookingPage from '@/app/reservations/bookings/[id]/page';
import GroupPage from '@/app/reservations/groups/[id]/page';
import GroupsPage from '@/app/reservations/groups/page';
import ReservationsPage from '@/app/reservations/page';

jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
let mockPerms = new Set<string>();
jest.mock('@/contexts/AuthContext', () => {
  const auth = () => ({ user: { id: 1 }, permissions: mockPerms, can: (p: string) => mockPerms.has(p) });
  return { useAuth: auth, usePermissions: auth };
});
const mockPush = jest.fn();
const mockRouter = { push: (x: string) => mockPush(x), replace: jest.fn() };
jest.mock('next/navigation', () => ({ useRouter: () => mockRouter, useParams: () => ({ id: '4' }) }));
jest.mock('../api', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), patch: jest.fn() } }));

const ALL = ['reservations.view', 'reservations.create', 'reservations.edit', 'reservations.cancel', 'guests.view', 'rooms.view',
  'frontdesk.checkin', 'frontdesk.checkout', 'billing.view', 'billing.payment'];
const room = (id: number, patch = {}) => ({
  id, confirmation_number: `R-${id}`, status: 'CONFIRMED', guest: { id, name: `Guest ${id}` }, room_type: 1, room_type_name: 'Standard',
  room_number: null, check_in_date: '2027-01-05', check_out_date: '2027-01-07', nights: 2, adults: 2, children: 0, total_amount: '200000.00',
  can_confirm: false, can_cancel: true, bill: null, ...patch,
});
const booking = {
  id: 4, code: 'BK-7K3F9Q', created_at: '2026-12-16T08:00:00Z', created_by_name: 'Desk', guest: { id: 1, first_name: 'Asha', last_name: 'Mushi' },
  group: null, check_in_date: '2027-01-05', check_out_date: '2027-01-07', currency: 'TZS',
  rooms: [
    room(1, { status: 'PENDING', can_confirm: true }),
    room(2, { status: 'CHECKED_IN', can_cancel: false, room_number: '204', bill: { id: 9, folio_number: 'F-9', status: 'OPEN', total: '236000.00', paid: '0.00', balance: '236000.00' } }),
  ],
  totals: { rooms: 2, statuses: { PENDING: 1, CHECKED_IN: 1 }, price: '400000.00', bills: { total: '236000.00', paid: '0.00', balance: '236000.00' } },
};
const group = {
  id: 4, name: 'Mushi wedding', code: 'GRP123', contact_name: 'Asha', contact_email: '', contact_phone: '', check_in_date: '2027-01-05',
  check_out_date: '2027-01-07', cutoff_date: null, nights: 2, rooms_blocked: 10, rooms_picked_up: 0, status: 'TENTATIVE', group_rate: '0.00',
  deposit_required: '0.00', notes: '', rooms: [], hold_state: 'NO_ROOMS',
};
const answers = (more: Record<string, unknown> = {}) => (api.get as jest.Mock).mockImplementation((url: string) => {
  for (const [end, data] of Object.entries(more)) if (url.endsWith(end)) return Promise.resolve({ data });
  if (url.endsWith('/rooms/types/')) return Promise.resolve({ data: [{ id: 1, name: 'Standard' }, { id: 2, name: 'Deluxe' }] });
  if (url.endsWith('/guests/')) return Promise.resolve({ data: [{ id: 1, first_name: 'Asha', last_name: 'Mushi' }] });
  return Promise.resolve({ data: [] });
});
const posts = (url: string) => (api.post as jest.Mock).mock.calls.filter(([u]) => u.endsWith(url)).map(([, body]) => body);

beforeEach(() => {
  mockPerms = new Set(ALL);
  jest.clearAllMocks();
  window.history.replaceState({}, '', '/reservations');
  (api.post as jest.Mock).mockResolvedValue({ data: {} });
});

describe('the booking page', () => {
  it('shows every room with its guest and bill, and where to check in and out', async () => {
    answers({ '/bookings/4/': booking });
    render(<BookingPage />);
    const rooms = await screen.findAllByTestId('booked-room');
    expect(rooms).toHaveLength(2);
    expect(within(rooms[1]).getByText(/Room 204/)).toBeTruthy();
    expect(within(rooms[1]).getByText('Bill F-9').getAttribute('href')).toBe('/billing/9');
    expect(within(rooms[0]).getByText('Check in').getAttribute('href')).toBe('/reservations?view=1&do=checkin');
    expect(within(rooms[1]).getByText('Check out').getAttribute('href')).toBe('/reservations?view=2&do=checkout');
    expect(within(rooms[1]).queryByText('Take this room off')).toBeNull();
  });

  it('cancelling all says first which room stays and why', async () => {
    answers({ '/bookings/4/': booking });
    (api.post as jest.Mock).mockResolvedValue({ data: { ...booking, cancelled: [1], kept: [{ id: 2, status: 'CHECKED_IN' }] } });
    render(<BookingPage />);
    fireEvent.click(await screen.findByText('Cancel all'));
    const panel = screen.getByRole('dialog');
    expect(panel.textContent).toContain('The guest is in the house');
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.click(within(panel).getByText('Cancel these rooms'));
    expect(await screen.findByText('Rooms cancelled: 1')).toBeTruthy();
    expect(posts('/bookings/4/cancel/')).toEqual([{ reason: '' }]);
  });

  it('pays for all rooms; a lost answer is sent again with the same key', async () => {
    answers({ '/bookings/4/': booking, '/billing/bookings/4/payments/': {
      booking: 4, currency: 'TZS', amount_due: '236000.00', balance: '236000.00', methods: [{ value: 'CASH', label: 'Cash', available: true }], company_accounts: [], bills: [] } });
    (api.post as jest.Mock).mockRejectedValueOnce(new Error('Network Error')).mockResolvedValue({ data: { payments: [1], balance: '0.00' } });
    render(<BookingPage />);
    fireEvent.click(await screen.findByText('Pay for all rooms'));
    fireEvent.click(await screen.findByText('Full balance'));
    const send = () => act(async () => { fireEvent.submit(document.getElementById('slideover-form')!); });
    await send();
    expect(screen.getByRole('alert').textContent).toContain('No answer from the server');
    await send();
    const sent = posts('/billing/bookings/4/payments/');
    expect(sent).toHaveLength(2);
    expect(sent[0]).toMatchObject({ amount: '236000', payment_method: 'CASH' });
    expect(sent[1].idempotency_key).toBe(sent[0].idempotency_key);
    expect(await screen.findByText(/All bills of the booking are paid/)).toBeTruthy();
  });

  it('a room added to the booking of a group is shown at the price it gets: that of the group', async () => {
    answers({ '/bookings/4/': { ...booking, group: { id: 4, code: 'GRP123', name: 'Mushi wedding' } }, '/groups/4/': { ...group, group_rate: '100000.00' } });
    render(<BookingPage />);
    fireEvent.click(await screen.findByText('Add a room'));
    await screen.findByText(/taken from those kept for it/);
    fireEvent.change(document.getElementById('room-type-0')!, { target: { value: '2' } });
    expect(screen.getByText(/nights at .*100,000/)).toBeTruthy();
    expect(posts('/calculate-price/')).toEqual([]);
  });

  it('a room is added on the dates of a room that stays on, not of one whose last night is over', async () => {
    const rooms = [room(1, { status: 'CHECKED_IN', can_cancel: false, check_in_date: '2020-01-01', check_out_date: '2020-01-03' }), room(2, { status: 'CHECKED_IN', check_out_date: '2099-01-07' })];
    answers({ '/bookings/4/': { ...booking, rooms } });
    render(<BookingPage />);
    fireEvent.click(await screen.findByText('Add a room'));
    expect(within(screen.getByRole('dialog')).getByText('R-2')).toBeTruthy();
  });

  it('who may only look has no buttons', async () => {
    mockPerms = new Set(['reservations.view']);
    answers({ '/bookings/4/': { ...booking, rooms: booking.rooms.map((r) => ({ ...r, bill: null })), totals: { ...booking.totals, bills: null } } });
    render(<BookingPage />);
    await screen.findAllByTestId('booked-room');
    ['Cancel all', 'Confirm all', 'Add a room', 'Pay for all rooms', 'Check in', 'Check out', 'Take this room off', 'Still to pay']
      .forEach((text) => expect(screen.queryByText(text)).toBeNull());
  });
});

describe('New reservation', () => {
  const open = async () => {
    window.history.replaceState({}, '', '/reservations?new=1');
    answers();
    render(<ReservationsPage />);
    await screen.findByText('Asha Mushi');
    fireEvent.change(document.getElementById('new-guest')!, { target: { value: '1' } });
    fireEvent.change(document.getElementById('new-in')!, { target: { value: '2027-01-05' } });
    fireEvent.change(document.getElementById('new-out')!, { target: { value: '2027-01-07' } });
    fireEvent.change(document.getElementById('room-type-0')!, { target: { value: '1' } });
  };
  const save = () => act(async () => { fireEvent.submit(document.getElementById('slideover-form')!); });

  it('one room is sent as it always was', async () => {
    await open();
    await save();
    expect(posts('/reservations/bookings/')).toEqual([]);
    expect(posts('/reservations/create/')).toEqual([expect.objectContaining({ guest_id: 1, room_type_id: 1, adults: 1, children: 0, check_in_date: '2027-01-05' })]);
  });

  it('the price of a room that was one of two does not stay behind, shown but not sent', async () => {
    answers();
    await open();
    fireEvent.click(screen.getByText('Add another room'));
    fireEvent.change(document.getElementById('rate-1')!, { target: { value: '50000' } });
    expect(screen.getByText(/2 nights at .*50,000/)).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Take out room 1'));
    expect(screen.queryByText(/50,000/)).toBeNull();
  });

  it('two rooms become one booking, and its page opens', async () => {
    await open();
    (api.post as jest.Mock).mockResolvedValue({ data: { id: 1, booking, reservations: [] } });
    fireEvent.click(screen.getByText('Add another room'));
    fireEvent.change(document.getElementById('room-type-1')!, { target: { value: '2' } });
    fireEvent.change(document.getElementById('guest-name-1')!, { target: { value: 'Juma Ali' } });
    await save();
    expect(posts('/reservations/create/')).toEqual([]);
    expect(posts('/reservations/bookings/')).toEqual([expect.objectContaining({
      guest_id: 1, idempotency_key: expect.any(String),
      rooms: [{ room_type_id: 1, adults: 1, children: 0 }, { room_type_id: 2, adults: 1, children: 0, guest_name: 'Juma Ali' }],
    })]);
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/reservations/bookings/4'));
  });
});

describe('groups', () => {
  it('an old group says that it keeps no rooms, and offers the room types', async () => {
    answers({ '/groups/4/': group });
    render(<GroupPage />);
    expect((await screen.findByRole('status')).textContent).toContain('keeps no rooms yet');
    fireEvent.click(screen.getByText('Choose room types'));
    expect(await screen.findByLabelText('Deluxe')).toBeTruthy();
  });

  it('a group that is not confirmed needs the last day before its rooms are kept', async () => {
    answers({ '/groups/': [] });
    render(<GroupsPage />);
    fireEvent.click((await screen.findAllByText('New group'))[0]);
    fireEvent.change(await screen.findByLabelText('Deluxe'), { target: { value: '3' } });
    for (const [id, value] of [['group-name', 'Tour'], ['group-in', '2027-01-05'], ['group-out', '2027-01-07'], ['group-contact', 'Ali']]) {
      fireEvent.change(document.getElementById(id)!, { target: { value } });
    }
    const save = () => act(async () => { fireEvent.submit(document.getElementById('slideover-form')!); });
    await save();
    expect(screen.getByRole('alert').textContent).toContain('until which the rooms are kept');
    expect(api.post).not.toHaveBeenCalled();
    fireEvent.change(document.getElementById('group-cutoff')!, { target: { value: '2027-01-01' } });
    (api.post as jest.Mock).mockResolvedValue({ data: { ...group, id: 8 } });
    await save();
    expect(posts('/groups/')[0]).toMatchObject({ name: 'Tour', cutoff_date: '2027-01-01', rooms: [{ room_type: 2, rooms: 3 }], group_rate: '0' });
    expect(mockPush).toHaveBeenCalledWith('/reservations/groups/8');
  });

  it('says why rooms are still kept although as many as wanted are booked', async () => {
    const rooms = (left: number) => [{ room_type: 1, room_type_name: 'Standard', rooms: 5, picked_up: 5, left }];
    answers({ '/groups/4/': { ...group, hold_state: 'HOLDING', rooms: rooms(5) } });
    const page = render(<GroupPage />);
    expect(await screen.findByText(/booked for fewer nights/)).toBeTruthy();
    page.unmount();
    answers({ '/groups/4/': { ...group, hold_state: 'HOLDING', rooms: rooms(0) } });
    render(<GroupPage />);
    await screen.findByRole('status');
    expect(screen.queryByText(/booked for fewer nights/)).toBeNull();
  });

  it('cancelling a group keeps its bookings unless told otherwise', async () => {
    const held = { ...group, hold_state: 'HOLDING', cutoff_date: '2027-01-01', rooms: [{ room_type: 1, room_type_name: 'Standard', rooms: 10, picked_up: 1, left: 9 }] };
    answers({ '/groups/4/': held, '/reservations/': [{ id: 1, confirmation_number: 'R-1', status: 'CONFIRMED', check_in_date: '2027-01-05', check_out_date: '2027-01-07', booking: null }] });
    (api.post as jest.Mock).mockResolvedValue({ data: { ...held, cancelled: 0, kept: [] } });
    render(<GroupPage />);
    expect((await screen.findByRole('status')).textContent).toContain('9');
    fireEvent.click(screen.getByText('Cancel group'));
    const panel = screen.getByRole('dialog');
    expect((within(panel).getByLabelText('Keep these bookings') as HTMLInputElement).checked).toBe(true);
    await act(async () => { fireEvent.click(within(panel).getAllByText('Cancel group').pop()!); });
    expect(posts('/groups/4/cancel/')).toEqual([{ cancel_bookings: false }]);
  });
});
