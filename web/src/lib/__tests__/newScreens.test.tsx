/** Walk-in, room move, loyalty and prices: what the person sees before saving is what is sent. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
jest.mock('next/link', () => ({ __esModule: true, default: ({ href, children }: any) => <a href={href}>{children}</a> }));
const mockUser = { is_superuser: false };
let mockAuth: any = {};
jest.mock('@/contexts/AuthContext', () => ({ useAuth: () => mockAuth, usePermissions: () => mockAuth }));

import realApi from '@/lib/api';
import GuestLoyalty from '@/components/GuestLoyalty';
import RoomMovePanel from '@/components/RoomMovePanel';
import LoyaltyPage from '@/app/guests/loyalty/page';
import DayPrices from '@/app/rates/DayPrices';
import Seasons from '@/app/rates/Seasons';
import { Season, addDays, bySeasonRank, groupDays, overlaps, ruleText } from '@/app/rates/shared';
import WalkInPage from '@/app/walk-in/page';
import { setPropertyCurrency } from '@/lib/format';

const api = realApi as unknown as Record<'get' | 'post' | 'patch' | 'delete', jest.Mock>;
const allow = (...codes: string[]) => { mockAuth = { can: (code: string) => codes.includes(code), permissions: new Set(codes), user: mockUser }; };
const nbsp = (text: string) => text.replace(/ /g, ' ');
const shows = (text: string) => expect(nbsp(document.body.textContent ?? '')).toContain(text);
const refuse = (status: number, data: object) => Promise.reject({ response: { status, data } });

beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset());
  sessionStorage.clear();
  setPropertyCurrency('TZS');
  window.scrollTo = jest.fn();
});

describe('walk-in', () => {
  const choices = (total = '118000.00') => ({
    check_in_date: '2026-12-16', check_out_date: '2026-12-17', currency: 'TZS', billing: true,
    methods: [{ value: 'CASH', label: 'Cash', available: true, reason: '', reference_required: false, second_currency: true }],
    types: [
      { id: 1, name: 'Standard', max_occupancy: 2, free: 2, no_price: '', second_currency: null,
        rooms: [{ id: 11, room_number: '101', clean: true }, { id: 12, room_number: '102', clean: false }],
        price: { nights: [{ date: '2026-12-16', rate: '100000.00' }], subtotal: '100000.00', tax: '18000.00', total } },
      { id: 2, name: 'Suite', max_occupancy: 2, free: 0, no_price: '', second_currency: null, rooms: [], price: null },
    ],
  });
  const fill = async () => {
    fireEvent.change(screen.getByLabelText('Phone *'), { target: { value: '0712345678' } });
    fireEvent.change(screen.getByLabelText('First Name *'), { target: { value: 'Juma' } });
    fireEvent.change(screen.getByLabelText('Last Name *'), { target: { value: 'Ali' } });
    fireEvent.click(await screen.findByRole('radio', { name: /Standard/ }));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Check the guest in' }) as HTMLButtonElement).disabled).toBe(false));
  };
  const press = () => fireEvent.submit(document.querySelector('form')!);

  beforeEach(() => {
    allow('frontdesk.checkin', 'reservations.create', 'guests.view', 'billing.payment', 'billing.view');
    api.get.mockImplementation((url: string) => Promise.resolve({ data: url.includes('search') ? { results: [] } : choices() }));
  });

  it('sends the total that was shown, with the payment, and says where the guest is', async () => {
    api.post.mockResolvedValue({ data: { id: 5, guest_name: 'Juma Ali', room_number: '101', folio_id: 7, reservation_id: 3,
      confirmation_number: 'R-1', check_out_date: '2026-12-17', currency: 'TZS', paid: '118000.00' } });
    render(<WalkInPage />);
    await fill();
    shows('TZS 118,000');
    expect((screen.getByRole('radio', { name: /Suite/ }) as HTMLInputElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText('The guest pays something now'));
    fireEvent.click(await screen.findByRole('button', { name: 'Full balance' }));
    press();
    await screen.findByText('Juma Ali is in room 101');
    const body = api.post.mock.calls[0][1];
    expect(body).toMatchObject({ room_id: 11, nights: '1', expected_total: '118000.00', same_phone_ok: false,
      guest: { first_name: 'Juma', last_name: 'Ali', phone: '0712345678' }, payment: { amount: '118000', payment_method: 'CASH' } });
    expect(body.idempotency_key).toBeTruthy();
    expect(screen.getByText('Open the bill').getAttribute('href')).toBe('/billing/7');
  });

  it('asks about a known phone number and takes the guest that was chosen', async () => {
    api.post.mockReturnValueOnce(refuse(409, { code: 'GUEST_KNOWN', error: 'There is already a guest with this phone number.',
      matches: [{ id: 9, first_name: 'Juma', last_name: 'Ali', phone: '+255712345678' }] }));
    render(<WalkInPage />);
    await fill();
    press();
    const box = (await screen.findByText('This phone number is known. Is it this guest?')).parentElement!;
    fireEvent.click(within(box).getByRole('button', { name: 'Yes, this one' }));
    api.post.mockReturnValueOnce(new Promise(() => {}));
    await waitFor(() => expect((screen.getByRole('button', { name: 'Check the guest in' }) as HTMLButtonElement).disabled).toBe(false));
    press();
    expect(api.post.mock.calls[1][1].guest_id).toBe(9);
    expect(api.post.mock.calls[1][1].guest).toBeUndefined();
  });

  it('a search that answers while the server asks does not take the question away', async () => {
    let found: (value: any) => void = () => {};
    api.get.mockImplementation((url: string) => (url.includes('search')
      ? new Promise((resolve) => { found = resolve; }) : Promise.resolve({ data: choices() })));
    const answer = refuse(409, { code: 'GUEST_KNOWN', error: 'There is already a guest with this phone number.',
      matches: [{ id: 9, first_name: 'Juma', last_name: 'Ali', phone: '+255712345678' }] });
    answer.catch(() => found({ data: { results: [] } }));
    api.post.mockReturnValueOnce(answer);
    render(<WalkInPage />);
    await fill();
    await waitFor(() => expect(api.get.mock.calls.some(([url]: any) => url.includes('search'))).toBe(true));
    press();
    await screen.findByText('This phone number is known. Is it this guest?');
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)); });
    screen.getByText('This phone number is known. Is it this guest?');
  });

  it('does not put a guest in a dirty room without a word, and offers no payment without the permission', async () => {
    allow('frontdesk.checkin', 'reservations.create');
    render(<WalkInPage />);
    await fill();
    expect(screen.queryByLabelText('The guest pays something now')).toBeNull();
    fireEvent.change(screen.getByLabelText('Room number'), { target: { value: '12' } });
    press();
    expect(api.post).not.toHaveBeenCalled();
    api.post.mockReturnValue(new Promise(() => {}));
    fireEvent.click(screen.getByRole('checkbox', { name: /not clean yet/ }));
    press();
    expect(api.post.mock.calls[0][1]).toMatchObject({ room_id: 12, dirty_ok: true });
  });
});

describe('room move', () => {
  const data = {
    check_in_id: 4, reservation_id: 3, guest_name: 'Asha M', confirmation_number: 'R-1', check_out_date: '2026-12-18', currency: 'TZS', guests: 2,
    room: { id: 11, room_number: '101', room_type_name: 'Standard' }, nights: [{ date: '2026-12-17', rate: '100000.00' }],
    price_now: { total: '100000.00', total_with_tax: '118000.00' },
    types: [{ id: 1, name: 'Standard', max_occupancy: 2, sold_out: false, new_price: null, no_price: '' },
      { id: 2, name: 'Suite', max_occupancy: 2, sold_out: true, new_price: { total: '250000.00', total_with_tax: '295000.00' }, no_price: '' }],
    rooms: [{ id: 12, room_number: '102', room_type: 1, room_type_name: 'Standard', clean: true },
      { id: 21, room_number: '201', room_type: 2, room_type_name: 'Suite', clean: true }],
  };
  const start = async (room: string) => {
    const moved = jest.fn();
    render(<RoomMovePanel of={{ reservation: 3 }} onClose={() => {}} onMoved={moved} />);
    fireEvent.change(await screen.findByLabelText('Free rooms'), { target: { value: room } });
    fireEvent.change(screen.getByLabelText('Why does the guest move? *'), { target: { value: 'Noise' } });
    return moved;
  };
  beforeEach(() => { api.get.mockResolvedValue({ data }); });

  it('the same type keeps the price without a question', async () => {
    api.post.mockResolvedValue({ data: { id: 1, room_number: '102' } });
    const moved = await start('12');
    shows('The price stays the same: TZS 118,000');
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Move guest' })); });
    expect(api.post.mock.calls[0][1]).toMatchObject({ new_room_id: 12, new_price: false, reason: 'Noise', sold_out_ok: false });
    expect(moved).toHaveBeenCalled();
  });

  it('another type: the desk chooses the price, and the sum it saw is sent', async () => {
    api.post.mockResolvedValue({ data: { id: 1, room_number: '201' } });
    await start('21');
    shows('All rooms of the type Suite are sold');
    const save = screen.getByRole('button', { name: 'Move guest' });
    fireEvent.click(save);
    expect(api.post).not.toHaveBeenCalled();
    shows('TZS 177,000 more than now');
    fireEvent.click(screen.getByRole('radio', { name: /Price of the new room/ }));
    await act(async () => { fireEvent.click(save); });
    expect(api.post.mock.calls[0][1]).toMatchObject({ new_price: true, expected_total: '250000.00', sold_out_ok: true });
  });
});

describe('loyalty', () => {
  const guest = {
    joined: true, loyalty_number: 'H-1', loyalty_points: 120, worth: '6000.00', level: { name: 'Gold', benefits: '', discount_percentage: '0' }, next_level: null,
    program: { id: 1, name: 'Club', currency: 'TZS', point_value: '50', spend_per_point: '1000' }, recent_transactions: [],
  };

  it('points by hand need a reason and go once; the buttons follow the permissions', async () => {
    allow('loyalty.view', 'loyalty.adjust');
    api.get.mockResolvedValue({ data: guest });
    api.post.mockResolvedValue({ data: { id: 1 } });
    render(<GuestLoyalty guestId={8} />);
    await screen.findByText('Gold');
    shows('120 (pays TZS 6,000)');
    expect(screen.queryByRole('button', { name: 'Take points' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Give points' }));
    expect((screen.getByLabelText('Reason *') as HTMLInputElement).required).toBe(true);
    fireEvent.change(screen.getByLabelText('Points to give *'), { target: { value: '30' } });
    fireEvent.change(screen.getByLabelText('Reason *'), { target: { value: 'Birthday' } });
    await act(async () => { fireEvent.submit(document.querySelector('form')!); });
    expect(api.post).toHaveBeenCalledWith('/api/v1/guests/8/loyalty/earn/', expect.objectContaining({ points: '30', description: 'Birthday', idempotency_key: expect.any(String) }));
  });

  it('the page explains the program in numbers of the hotel', async () => {
    allow('loyalty.view', 'loyalty.manage');
    api.get.mockImplementation((url: string) => Promise.resolve({
      data: url.includes('members') ? { results: [], count: 0, summary: { members: 0, points: 0, worth: '0.00', currency: 'TZS' } }
        : url.includes('tiers') ? [] : [{ id: 1, name: 'Club', description: '', point_value: '50.00', spend_per_point: '1000.00', is_active: true }],
    }));
    render(<LoyaltyPage />);
    await screen.findByText('How Club works');
    shows('1 point for every TZS 1,000 paid');
    shows('1 point pays TZS 50 of a bill: 100 points pay TZS 5,000.');
    shows('gets back 5%');
  });
});

describe('prices', () => {
  const s = (id: number, start: string, end: string, priority = 0, on = true): Season => ({ id, name: `S${id}`, start_date: start, end_date: end, priority, is_active: on });

  it('ranks overlapping seasons like the server', () => {
    const high = s(1, '2026-12-01', '2027-01-31'); const feast = s(2, '2026-12-24', '2026-12-26', 5); const late = s(3, '2026-12-10', '2026-12-20');
    expect([high, feast, late].sort(bySeasonRank).map((x) => x.id)).toEqual([2, 3, 1]);
    expect(overlaps(high, [high, feast, late, s(4, '2026-12-24', '2026-12-24', 0, false)]).map((x) => x.id)).toEqual([2, 3]);
    render(<Seasons seasons={[high, feast]} onChange={async () => {}} onPrices={() => {}} say={() => {}} />);
    expect(screen.getByText('On shared days S2 counts first.')).toBeTruthy();
    expect(screen.getByText('On shared days it counts before S1.')).toBeTruthy();
  });

  it('days in a row with the same price are one line', () => {
    const day = (id: number, date: string, rate: string | null, extra = {}) => ({ id, room_type: 1, room_type_name: 'Standard', rate_plan: null, rate_plan_name: null, date, rate, is_closed: false, ...extra });
    const groups = groupDays([day(3, '2027-01-01', '5'), day(1, '2026-12-30', '5'), day(2, '2026-12-31', '5.00'), day(4, '2027-01-02', null, { is_closed: true }), day(5, '2027-01-05', '5')]);
    expect(groups.map((g) => [g.from, g.to])).toEqual([['2026-12-30', '2027-01-01'], ['2027-01-02', '2027-01-02'], ['2027-01-05', '2027-01-05']]);
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01');
    expect(ruleText({ date: '', rate: '1', closed: false, source: 'WEEKDAY', season: 'High', plan: null, rules: [] })).toBe('Weekday price: High');
  });

  it('closing days sends no price', async () => {
    api.get.mockResolvedValue({ data: [] });
    api.post.mockResolvedValue({ data: { days: 2 } });
    render(<DayPrices plans={[]} roomTypes={[{ id: 1, name: 'Standard' }]} start={null} onStarted={() => {}} currency="TZS" step="1" say={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Set days' }));
    fireEvent.change(screen.getByLabelText('First night *'), { target: { value: '2030-01-01' } });
    fireEvent.change(screen.getByLabelText('Last night *'), { target: { value: '2030-01-02' } });
    fireEvent.click(screen.getByLabelText(/Closed for sale/));
    await act(async () => { fireEvent.submit(document.getElementById('slideover-form')!); });
    expect(api.post.mock.calls[0][1]).toEqual({ room_types: [1], rate_plan: null, start_date: '2030-01-01', end_date: '2030-01-02', weekdays: [], rate: null, is_closed: true });
  });
});
