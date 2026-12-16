/** Screens whose lists, totals or saved values said something that was not so. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
const mockRouter = { push: jest.fn(), back: jest.fn() };
const mockParams = { id: '7' };
jest.mock('next/navigation', () => ({ useRouter: () => mockRouter, useParams: () => mockParams }));
const mockAuth = { can: () => true, permissions: new Set<string>(['reservations.view']), actingProperty: { id: 3 } };
jest.mock('@/contexts/AuthContext', () => ({ useAuth: () => mockAuth, usePermissions: () => mockAuth }));

import realApi from '@/lib/api';
import { setPropertyCurrency } from '@/lib/format';
import { toLocalDateString } from '@/lib/dates';
import AuditLogsPage from '@/app/audit-logs/page';
import BillingPage from '@/app/billing/page';
import GuestsPage from '@/app/guests/page';
import NightAuditPage from '@/app/night-audit/page';
import PaymentFields, { EMPTY_PAYMENT } from '@/components/billing/PaymentFields';
import EditReservationPage from '@/app/reservations/[id]/edit/page';
import RoomsPage from '@/app/rooms/page';
import RatesPage from '@/app/rates/page';
import ReservationsPage from '@/app/reservations/page';
import ReservationCalendarPage from '@/app/reservations/calendar/page';

const api = realApi as unknown as Record<'get' | 'post' | 'patch', jest.Mock>;
const text = () => (document.body.textContent || '').replace(/ /g, ' ');
const list = (results: any[]) => Promise.resolve({ data: { count: results.length, next: null, results } });

beforeEach(() => { jest.clearAllMocks(); setPropertyCurrency('TZS'); });

const folio = (id: number, due: string, extra: any = {}) => ({
  id, folio_number: `F-${id}`, status: 'OPEN', guest_name: `Guest ${id}`, room_number: '101', total_charges: '85000.00',
  total_payments: '0.00', balance: due, amount_due: due, open_date: '2026-12-15', close_date: null, ...extra,
});

describe('billing list', () => {
  it('a credit of one guest does not hide the debt of another', async () => {
    api.get.mockReturnValue(list([folio(1, '100000.00'), folio(2, '-100000.00')]));
    render(<BillingPage />);
    const card = (await screen.findByText('Total Outstanding')).closest('div')!;
    await waitFor(() => expect(text()).toContain('Guest 1'));
    expect(card.parentElement!.textContent!.replace(/ /g, ' ')).toContain('TZS 100,000');
    expect(text()).toContain('The hotel owes guests TZS 100,000');
  });

  it('charges (with tax) less payments is the balance of the row', async () => {
    api.get.mockReturnValue(list([folio(1, '50150.00', { total_payments: '50150.00' })]));   // 85,000 + 18 % VAT
    render(<BillingPage />);
    const row = (await screen.findByText('Guest 1')).closest('tr')!;
    expect(within(row).getAllByRole('cell').slice(3, 6).map((c) => c.textContent!.replace(/ /g, ' ')))
      .toEqual(['TZS 100,300', 'TZS 50,150', 'TZS 50,150']);
  });

  it('thousands of folios do not make thousands of page buttons', async () => {
    api.get.mockReturnValue(list(Array.from({ length: 2000 }, (_, i) => folio(i, '0.00'))));
    render(<BillingPage />);
    expect(await screen.findByText('Page 1 of 200')).toBeTruthy();
    expect(screen.getAllByRole('button').length).toBeLessThan(20);
  });
});

const booking = (id: number, extra: any = {}) => ({
  id, confirmation_number: `KIGA${id}`, guest: { id, first_name: 'Asha', last_name: `Mushi ${id}`, email: '', phone: '' },
  rooms: [], assigned_room_number: null, check_in_date: toLocalDateString(), check_out_date: toLocalDateString(), nights: 1,
  adults: 1, children: 0, status: 'CONFIRMED', source: 'WALK_IN', total_amount: '1.00', created_at: '2026-12-15T10:00:00Z', ...extra,
});

describe('reservations', () => {
  it('finds a guest by first and last name together, and by room', async () => {
    api.get.mockReturnValue(list([booking(1), booking(2, { assigned_room_number: '401', guest: { first_name: 'Neema', last_name: 'Mushi' } })]));
    render(<ReservationsPage />);
    await screen.findByText('KIGA1');
    const box = screen.getByPlaceholderText(/Search confirmation/);
    fireEvent.change(box, { target: { value: 'asha mushi' } });
    expect(screen.queryByText('KIGA1')).toBeTruthy();
    expect(screen.queryByText('KIGA2')).toBeNull();
    fireEvent.change(box, { target: { value: 'Mushi 401 ' } });
    expect(screen.queryByText('KIGA2')).toBeTruthy();
    expect(screen.queryByText('KIGA1')).toBeNull();
  });
});

describe('calendar', () => {
  it('leaves out cancelled bookings and no-shows, and shows the whole day on request', async () => {
    api.get.mockReturnValue(list([
      ...[1, 2, 3, 4, 5].map((n) => booking(n, { guest: { first_name: `Guest${n}` } })),
      booking(6, { status: 'CANCELLED', guest: { first_name: 'Cancelled' } }), booking(7, { status: 'NO_SHOW', guest: { first_name: 'Noshow' } }),
    ]));
    render(<ReservationCalendarPage />);
    fireEvent.click(await screen.findByRole('button', { name: '+2 more' }));
    expect(screen.getByText(/Guest5/)).toBeTruthy();
    expect(screen.queryByText(/Cancelled|Noshow/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Show less' }));
    expect(screen.queryByText(/Guest5/)).toBeNull();
  });
});

describe('night audit', () => {
  it('the total of the financial summary is the sum of its lines', async () => {
    api.get.mockImplementation((url: string) => (url.includes('/daily/')
      ? Promise.resolve({ data: { room_revenue: 2528000, fb_revenue: 237000, other_revenue: 0, total_revenue: 17341300, in_house: 8 } })
      : list([])));
    render(<NightAuditPage />);
    await waitFor(() => expect(text()).toContain('Total RevenueTZS 2,765,000Money received'));
    expect(text()).not.toContain('17,341,300');
    expect(text()).toContain('Dirty—');   // not sent by the server: no "Dirty 0"
  });
});

describe('guest form', () => {
  it('an emptied field is saved empty', async () => {
    api.get.mockReturnValue(list([{
      id: 9, first_name: 'Asha', last_name: 'Mushi', email: 'wrong@example.com', phone: '+255700000001', nationality: 'KE', date_of_birth: '1990-01-01',
    }]));
    api.patch.mockResolvedValue({ data: {} });
    render(<GuestsPage />);
    fireEvent.click(await screen.findByTitle('Edit'));
    fireEvent.change(screen.getByDisplayValue('wrong@example.com'), { target: { value: '' } });
    fireEvent.change(screen.getByDisplayValue('1990-01-01'), { target: { value: '' } });
    await act(async () => { fireEvent.submit(document.getElementById('slideover-form')!); });
    const [url, body] = api.patch.mock.calls[0];
    expect(url).toBe('/api/v1/guests/9/');
    expect(body).toMatchObject({ email: '', date_of_birth: null, nationality: 'KE' });
  });
});

describe('audit log', () => {
  it('another filter starts at its first page', async () => {
    api.get.mockImplementation(() => Promise.resolve({ data: { count: 60, results: [{ id: 1, timestamp: '2026-12-15T10:00:00Z', action: 'LOGIN', model_name: 'user' }] } }));
    render(<AuditLogsPage />);
    await screen.findByText('Page 1 of 3');
    fireEvent.click(screen.getByTitle('Next'));
    await screen.findByText('Page 2 of 3');
    fireEvent.change(screen.getByDisplayValue('All Actions'), { target: { value: 'LOGIN' } });
    await waitFor(() => expect(api.get.mock.calls.at(-1)![1].params).toMatchObject({ page: 1, action: 'LOGIN' }));
  });
});

describe('rates', () => {
  it('names the rate type in words, and one tap too many does not make a second plan', async () => {
    api.get.mockReturnValue(list([{ id: 1, name: 'Standard', code: 'STD', rate_type: 'BAR', description: '', is_active: true }]));
    let done: (v: any) => void = () => {};
    api.post.mockReturnValue(new Promise((resolve) => { done = resolve; }));
    render(<RatesPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'Rate Plans' }));
    expect(await screen.findByText('Best Available Rate')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'New Rate Plan' }));
    const save = await screen.findByRole('button', { name: 'Create Rate' }) as HTMLButtonElement;
    fireEvent.submit(document.getElementById('slideover-form')!);
    expect(save.disabled).toBe(true);
    await act(async () => { done({ data: {} }); });
  });
});

it('the full balance is filled in as shillings, without cents', async () => {
  api.get.mockResolvedValue({ data: { currency: 'TZS', balance: '40570.00', methods: [], company_accounts: [], second_currency: null } });
  const onChange = jest.fn();
  render(<PaymentFields folioId={1} form={EMPTY_PAYMENT} onChange={onChange} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Full balance' }));
  expect(onChange).toHaveBeenCalledWith({ amount: '40570' });
});

it('an emptied number of children is saved as 0', async () => {
  api.get.mockResolvedValue({ data: booking(7, { children: 2 }) });
  api.patch.mockResolvedValue({ data: {} });
  const { container } = render(<EditReservationPage />);
  const children = await screen.findByDisplayValue('2');
  fireEvent.change(children, { target: { value: '' } });
  await act(async () => { fireEvent.submit(container.querySelector('form')!); });
  expect(api.patch.mock.calls[0][1]).toMatchObject({ adults: 1, children: 0 });
});

it('choosing a room status keeps the counts of all rooms', async () => {
  const rooms = [{ id: 1, room_number: '101', status: 'VC' }, { id: 2, room_number: '102', status: 'VC' }, { id: 3, room_number: '103', status: 'OC' }];
  api.get.mockImplementation((url: string, config?: any) => list(url === '/api/v1/rooms/'
    ? rooms.filter((r) => !config?.params?.status || r.status === config.params.status) : []));
  render(<RoomsPage />);
  await screen.findByText('Room 103');
  fireEvent.click(screen.getByRole('button', { name: /Vacant Clean/ }));
  await waitFor(() => expect(screen.queryByText('Room 103')).toBeNull());
  expect(screen.getByRole('button', { name: /Occupied Clean/ }).textContent).toContain('1');
  expect(screen.getByText('Total Rooms').parentElement!.textContent).toContain('3');
});
