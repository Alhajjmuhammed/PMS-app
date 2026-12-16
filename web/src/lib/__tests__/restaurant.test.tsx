/** The plan, the connection, the statement and the settings of one stay. */
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import PlanPage from '@/app/plan/page';
import RestaurantPage from '@/app/restaurant/page';
import RestaurantChargesPage from '@/app/restaurant-charges/page';
import StayRoomCharges from '@/components/StayRoomCharges';
import { restaurantLink } from '@/lib/restaurantLink';

const mockRefresh = jest.fn();
let mockAuth: any;
jest.mock('@/contexts/AuthContext', () => ({ useAuth: () => mockAuth }));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn() }) }));

const httpError = (status: number, data: any = {}) => ({ response: { status, data } });
const button = (name: string) => screen.queryByRole('button', { name }) as HTMLButtonElement;
const link = { id: 3, name: 'Bistro', state: 'connected', address: 'https://pos.test/', currency: 'USD',
  connected_at: '2026-12-15T08:00:00Z', disconnected_at: null, last_call_at: null, code_until: null };
const overview = (extra: any = {}) => ({
  settings: { enabled: true, stay_limit: '500000.00', receipt_by: 'restaurant' }, currency: 'TZS', second_currency: null,
  links: [link], can_connect: false, can_see_statement: true, ...extra,
}) as any;

beforeEach(() => {
  mockRefresh.mockClear();
  mockAuth = { user: { restaurant_link: true }, isSystemAdmin: false, refreshUser: mockRefresh };
  jest.spyOn(restaurantLink, 'test').mockResolvedValue({ ok: true, enabled: true, message: 'The connection works.' });
});
afterEach(() => jest.restoreAllMocks());

describe('plan', () => {
  const info = (extra = {}) => ({
    property: { id: 1, name: 'Kilimani' }, plan: '', connected: 0,
    plans: [{ value: 'hotel_only', label: 'Hotel only' }, { value: 'all_in_one', label: 'All in one' }],
    small_pos: { on: true, orders: 4, open_orders: [], open_count: 0 }, ...extra,
  }) as any;

  it('asks before the small POS is hidden', async () => {
    jest.spyOn(restaurantLink, 'plan').mockResolvedValue(info());
    const save = jest.spyOn(restaurantLink, 'savePlan')
      .mockRejectedValueOnce(httpError(409, { code: 'CONFIRM', error: 'It has 4 orders.' }))
      .mockResolvedValueOnce(info({ plan: 'all_in_one' }));
    render(<PlanPage />);
    fireEvent.click(await screen.findByRole('button', { name: /All in one/ }));
    await screen.findByText('It has 4 orders.');
    fireEvent.click(button('Change plan'));
    await screen.findByText('Current plan');
    expect(save.mock.calls).toEqual([['all_in_one', false], ['all_in_one', true]]);
    expect(mockRefresh).toHaveBeenCalled();
  });

  it('names the open orders that block it', async () => {
    jest.spyOn(restaurantLink, 'plan').mockResolvedValue(info());
    jest.spyOn(restaurantLink, 'savePlan').mockRejectedValue(httpError(409, { code: 'OPEN_ORDERS', error: 'Close them first.',
      small_pos: { on: true, orders: 4, open_count: 1, open_orders: [{ id: 9, order_number: 'POS-9', total: '7000.00', room: '101' }] } }));
    render(<PlanPage />);
    fireEvent.click(await screen.findByRole('button', { name: /Hotel only/ }));
    await screen.findByText('Close them first.');
    expect(screen.getByText(/POS-9 · Room 101/)).toBeTruthy();
    expect(button('Change plan')).toBeNull();
  });
});

describe('connection', () => {
  it('a manager changes the settings but cannot make codes or disconnect', async () => {
    jest.spyOn(restaurantLink, 'overview').mockResolvedValue(overview());
    const save = jest.spyOn(restaurantLink, 'save').mockResolvedValue(overview());
    render(<RestaurantPage />);
    const limit = await screen.findByLabelText(/Limit for each stay/);
    for (const name of ['Connect a restaurant', 'New code', 'Disconnect']) expect(button(name)).toBeNull();
    fireEvent.change(limit, { target: { value: ' ' } });
    fireEvent.click(button('Save'));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ enabled: true, stay_limit: null, receipt_by: 'restaurant' }));
  });

  it('says by itself what is missing on each side', async () => {
    const off = 'The connection works, but charging to rooms is switched off in the restaurant system.';
    jest.spyOn(restaurantLink, 'overview').mockResolvedValue(overview({ off_because: 'billing',
      links: [link, { ...link, id: 4, state: 'disconnected' }] }));
    const test = jest.spyOn(restaurantLink, 'test').mockResolvedValue({ ok: true, enabled: false, message: off });
    render(<RestaurantPage />);
    await screen.findByText(off);
    expect(test.mock.calls).toEqual([[3]]);
    expect(screen.getByText(/billing module of this hotel is switched off/)).toBeTruthy();
  });

  it('shows the code once and forgets it', async () => {
    mockAuth = { ...mockAuth, isSystemAdmin: true };
    jest.spyOn(restaurantLink, 'overview').mockResolvedValue(overview({ can_connect: true }));
    jest.spyOn(restaurantLink, 'newCode').mockResolvedValue({ code: 'EFX1.abc', valid_until: '2026-12-15T09:00:00Z' });
    render(<RestaurantPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Connect a restaurant' }));
    expect((await screen.findByRole('textbox', { name: 'Connection code' }) as HTMLTextAreaElement).value).toBe('EFX1.abc');
    fireEvent.click(button('I have copied it'));
    expect(document.body.innerHTML).not.toContain('EFX1.abc');
  });

  it('names the waiting charges before disconnecting', async () => {
    jest.spyOn(restaurantLink, 'overview').mockResolvedValue(overview({ can_connect: true }));
    const end = jest.spyOn(restaurantLink, 'disconnect')
      .mockRejectedValueOnce(httpError(409, { code: 'CONFIRM', error: 'One charge is waiting.',
        waiting: [{ key: 'k', order_number: 'A-7', amount: '12.50', currency: 'USD' }] }))
      .mockResolvedValueOnce({} as any);
    render(<RestaurantPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }));
    fireEvent.click(screen.getAllByRole('button', { name: 'Disconnect' }).pop()!);
    await screen.findByText(/Order A-7/);
    fireEvent.click(button('Disconnect anyway'));
    await waitFor(() => expect(end.mock.calls).toEqual([[3, false], [3, true]]));
  });

  it('a hotel without the plan: the admin is sent to it, staff see no more than that', async () => {
    jest.spyOn(restaurantLink, 'overview').mockRejectedValue(httpError(404));
    const first = render(<RestaurantPage />);
    await screen.findByText(/does not use room charges/);
    expect(screen.queryByText('Open the plan')).toBeNull();
    first.unmount();
    mockAuth = { ...mockAuth, isSystemAdmin: true };
    render(<RestaurantPage />);
    expect((await screen.findByText('Open the plan')).getAttribute('href')).toBe('/plan');
  });
});

describe('statement', () => {
  const row = { id: 1, at: '2026-12-15T10:00:00Z', restaurant: 'Bistro', outlet: 'Terrace', cashier: 'Neema', order_number: 'A-7',
    room: '101', guest: 'Ann Lee', folio_id: 5, folio_number: 'F-5', amount: '10.00', currency: 'USD', amount_posted: '25000.00',
    currency_posted: 'TZS', reversed: true, reversed_by: 'Neema', reverse_reason: 'Wrong room' };
  const statement = { from: '', to: '', charges: [row], currency: 'TZS', total: '25000.00', taken_back: '25000.00', net_total: '0.00',
    links: [{ id: 3, name: 'Bistro', connected: true }] } as any;

  it('shows both currencies, the reason, and the differences', async () => {
    jest.spyOn(restaurantLink, 'statement').mockResolvedValue(statement);
    jest.spyOn(restaurantLink, 'differences').mockResolvedValue({ matched: 2, differences: [{ kind: 'missing_hotel',
      text: 'The restaurant has this charge, the hotel does not.', key: 'k9', order_number: 'A-9', room: '', guest: '',
      at: '2026-12-15T10:00:00Z', hotel_amount: null, restaurant_amount: '8.00', currency: 'USD' }] });
    render(<RestaurantChargesPage />);
    await screen.findByText('Wrong room, Neema');
    expect(screen.getByText(/USD\s10\.00/)).toBeTruthy();
    fireEvent.click(button('Check differences'));
    await screen.findByText(/the hotel does not/);
    expect(screen.getByText(/Hotel: Not there/)).toBeTruthy();
  });

  it('says it when the restaurant does not answer', async () => {
    jest.spyOn(restaurantLink, 'statement').mockResolvedValue(statement);
    jest.spyOn(restaurantLink, 'differences').mockRejectedValue(httpError(409, { error: 'The restaurant did not answer.' }));
    render(<RestaurantChargesPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Check differences' }));
    await screen.findByText('The restaurant did not answer.');
    expect(screen.queryByText(/No differences/)).toBeNull();
  });
});

describe('one stay', () => {
  const stay = (extra = {}) => ({ enabled: true, no_charges: false, limit: null, hotel_limit: '500000.00', charged: '25000.00',
    limit_left: '475000.00', currency: 'TZS', can_change: true, ...extra }) as any;

  it('saves a limit of its own', async () => {
    jest.spyOn(restaurantLink, 'stay').mockResolvedValue(stay());
    const save = jest.spyOn(restaurantLink, 'saveStay').mockResolvedValue(stay({ limit: '90000.00' }));
    render(<StayRoomCharges reservationId={8} />);
    fireEvent.change(await screen.findByLabelText(/Limit for this guest/), { target: { value: '90000' } });
    fireEvent.click(button('Save'));
    await screen.findByText('Saved');
    expect(save).toHaveBeenCalledWith(8, { no_charges: false, limit: '90000' });
  });

  it('a person who may not change it only reads', async () => {
    jest.spyOn(restaurantLink, 'stay').mockResolvedValue(stay({ can_change: false, no_charges: true }));
    render(<StayRoomCharges reservationId={8} />);
    await screen.findByText('No room charges for this guest');
    expect(button('Save')).toBeNull();
  });

  it('shows nothing when the hotel has no restaurant', async () => {
    jest.spyOn(restaurantLink, 'stay').mockRejectedValue(httpError(404));
    const { container } = render(<StayRoomCharges reservationId={8} />);
    await waitFor(() => expect(restaurantLink.stay).toHaveBeenCalled());
    expect(container.textContent).toBe('');
  });
});
