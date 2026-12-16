/** Mainland, Zanzibar or another country: the words, the setting, the taxes and the payroll rates of a hotel. */
import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
const mockPush = jest.fn();
jest.mock('next/navigation', () => ({
  useParams: () => ({ id: '7' }), usePathname: () => '/x', useRouter: () => ({ push: mockPush, back: jest.fn() }),
}));
let mockUser: any;
jest.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({
    user: mockUser, isSystemAdmin: false, actingProperty: { id: 3, name: 'Mwezi' }, refreshUser: jest.fn(), can: () => true,
  }),
  usePermissions: () => ({ can: () => true }),
}));

import PropertyPage from '@/app/property/page';
import HotelTaxes from '@/app/property/HotelTaxes';
import RatesPage from '@/app/payroll/rates/page';
import ReportsPage from '@/app/payroll/reports/page';
import RunPage from '@/app/payroll/runs/[id]/page';
import EditReservationPage from '@/app/reservations/[id]/edit/page';
import TaxList from '@/components/billing/TaxList';
import InvoiceDocument from '@/components/InvoiceDocument';
import LanguageBoundary from '@/components/LanguageBoundary';
import realApi from '@/lib/api';
import { getPlace, placeOf, setLanguage, setPlace, t, tIn, tServer, translate } from '@/lib/i18n';
import places from '../places.json';
import sw from '../sw.json';

const api = realApi as unknown as Record<'get' | 'post' | 'put' | 'patch' | 'delete', jest.Mock>;
const body = () => (document.body.textContent || '').replace(/ /g, ' ');
const button = (name: string | RegExp) => screen.getByRole('button', { name });
/** Answers by the end of the address. */
const serve = (answers: Record<string, unknown>) => api.get.mockImplementation((url: string) => {
  const key = Object.keys(answers).sort((a, b) => b.length - a.length).find((k) => url.endsWith(k));
  return key ? Promise.resolve({ data: answers[key] }) : Promise.reject(new Error(`no answer for ${url}`));
});

beforeEach(() => {
  jest.clearAllMocks();
  mockUser = { is_property_admin: true, assigned_property: { name: 'Mwezi', location: 'ZANZIBAR' } };
  act(() => { setLanguage('en'); setPlace(''); });
});

describe('words', () => {
  const swahili: Record<string, string> = sw;
  const tables = places as unknown as Record<string, Record<string, string>>;

  it('follow the place, in both languages', () => {
    expect([t('NSSF'), t('Missing TRA Receipts')]).toEqual(['NSSF', 'Missing TRA Receipts']);
    setPlace('MAINLAND');
    expect([getPlace(), t('NSSF')]).toEqual(['', 'NSSF']);
    setPlace('ZANZIBAR');
    expect([t('NSSF'), t('Missing TRA Receipts'), t('Rooms')]).toEqual(['ZSSF', 'Missing ZRA Receipts', 'Rooms']);
    expect(translate('en', 'NSSF')).toBe('NSSF');   // a paper says itself what it is called
    expect(tIn('MAINLAND', 'NSSF')).toBe('NSSF');
    setLanguage('sw');
    expect(t('TRA receipt')).toBe('Risiti ya ZRA');
    expect(tServer('TRA receipt')).toBe('Risiti ya ZRA');
    setPlace('OTHER');
    expect(t('TRA receipt')).not.toMatch(/TRA|ZRA/);
  });

  it('a group of hotels gets words that fit all of them', () => {
    expect([placeOf([]), placeOf(['', 'MAINLAND']), placeOf(['ZANZIBAR']), placeOf(['', 'ZANZIBAR'])]).toEqual(['', 'MAINLAND', 'ZANZIBAR', 'OTHER']);
  });

  it('every text that names the TRA, an EFD or the NSSF has one for Zanzibar and for other countries', () => {
    // texts about a place itself: the certainty of the suggested rates, the setting;
    // lines of the activity log: the server wrote them with the name of that time
    const about = /^(PAYE is paid to the TRA, by|The same tax bands|Tax bands, non-residents|3\.5% from 10|10% and 10%|It decides the names|TRA receipt \{number\} )/;
    const named = Object.keys(swahili).filter((k) => /\b(TRA|EFD|VFD|NSSF)\b/.test(k) && !about.test(k));
    expect(named.length).toBeGreaterThan(30);
    for (const place of ['ZANZIBAR', 'OTHER']) expect(named.filter((k) => !tables[place][k])).toEqual([]);
    for (const [place, table] of Object.entries(tables)) {
      const wrong = place === 'ZANZIBAR' ? /\b(TRA|EFD|VFD|NSSF|WCF)\b/ : /\b(TRA|EFD|VFD|NSSF|WCF|ZRA|ZSSF|SDL|HESLB|TIN|VRN)\b/;
      for (const text of Object.values(table)) {
        expect(text).not.toMatch(wrong);
        expect(swahili[text]).toBeTruthy();
        expect(swahili[text]).not.toMatch(wrong);
      }
    }
  });

  it('the screen is drawn again when the place changes', () => {
    render(<LanguageBoundary><Words /></LanguageBoundary>);
    expect(screen.getByRole('heading')).toHaveTextContent('NSSF');
    act(() => setPlace('ZANZIBAR'));
    expect(screen.getByRole('heading')).toHaveTextContent('ZSSF');
  });
});
const Words = () => <h1>{t('NSSF')}</h1>;

describe('the setting', () => {
  const hotel = (extra = {}) => ({
    id: 3, name: 'Mwezi', currency: 'TZS', timezone: 'Africa/Dar_es_Salaam', no_show_percent: '0', tax_id: '1', vrn: '2', location: '',
    location_suggestion: 'ZANZIBAR', zra_number: '', ...extra,
  });
  const answers = (extra = {}) => ({
    '/properties/3/': hotel(extra), '/exchange-rate/': { currency: 'TZS', current: null, history: [] }, '/taxes/': [],
    '/taxes/advice/': { location: '', suggestions: [], warnings: [] }, '/loyalty/': {},
  });

  it('is suggested, never chosen by itself, and asks before it changes', async () => {
    serve(answers());
    api.patch.mockResolvedValue({ data: hotel({ location: 'ZANZIBAR' }) });
    render(<PropertyPage />);
    const select = await screen.findByLabelText('Place') as HTMLSelectElement;
    expect(select.value).toBe('');
    expect(body()).toContain('From the address it looks like: Zanzibar.');
    expect(body()).not.toContain('Legal Notice 106');
    fireEvent.change(select, { target: { value: 'ZANZIBAR' } });
    expect(select.value).toBe('');
    expect(body()).toContain('Bills, invoices, receipts and approved payslips stay exactly as they are');
    expect(body()).toContain('the rates have to be entered and confirmed for the new place');
    fireEvent.click(button('Cancel'));
    fireEvent.change(select, { target: { value: 'MAINLAND' } });
    expect(body()).toContain('It already works that way');
    fireEvent.change(select, { target: { value: 'ZANZIBAR' } });
    fireEvent.click(button('Yes, it is there'));
    expect(select.value).toBe('ZANZIBAR');
    expect(screen.getByLabelText('Another ZRA number (optional)')).toBeTruthy();
    fireEvent.click(button('Save Settings'));
    await waitFor(() => expect(api.patch.mock.calls[0][1].location).toBe('ZANZIBAR'));
    // now it is stored: what the law wants and this system does not do
    expect(await screen.findByText(/Legal Notice 106 of 2026/)).toHaveTextContent('not approved by the ZRA and not connected');
  });

  it('is for the owner', async () => {
    mockUser.is_property_admin = false;
    serve(answers({ location: 'ZANZIBAR' }));
    render(<PropertyPage />);
    expect((await screen.findByLabelText('Place') as HTMLSelectElement).disabled).toBe(true);
    expect(body()).toContain('Only the owner or the system administrator can choose this.');
  });

  it('says nothing about Zanzibar to a mainland hotel', async () => {
    serve(answers({ location: 'MAINLAND', location_suggestion: '' }));
    render(<PropertyPage />);
    await screen.findByLabelText('Place');
    expect(body()).not.toMatch(/VFMS|Legal Notice|Another ZRA number/);
  });
});

describe('taxes', () => {
  const INFRA = {
    kind: 'INFRASTRUCTURE', code: 'INFRA', name: 'Infrastructure tax', rate: '', is_percentage: false, per_person: true, currency: 'USD',
    applies_to_room: true, applies_to_services: false, why: 'For each guest and night, in US dollars: 1 to 5 by star class. Ask your accountant for the amount of your hotel, and whether children count.',
  };

  it('a usual one is added only after somebody typed and saved it', async () => {
    serve({ '/taxes/': [], '/taxes/advice/': { location: 'ZANZIBAR', suggestions: [INFRA], warnings: [] } });
    api.post.mockResolvedValue({ data: {} });
    render(<HotelTaxes propertyId={3} currency="TZS" canManage />);
    expect(await screen.findByText('No tax is charged.')).toBeTruthy();
    fireEvent.click(button('Add'));
    expect(api.post).not.toHaveBeenCalled();
    const amount = screen.getByLabelText('Amount for one guest and night *') as HTMLInputElement;
    expect(amount.value).toBe('');
    fireEvent.change(amount, { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('Exchange rate for this tax'), { target: { value: '2500' } });
    fireEvent.click(screen.getByLabelText('Children count too'));
    fireEvent.click(button('Save'));
    await waitFor(() => expect(api.post).toHaveBeenCalled());
    expect(api.post.mock.calls[0][1]).toEqual({
      name: 'Infrastructure tax', code: 'INFRA', kind: 'INFRASTRUCTURE', property: 3, is_percentage: false, per_person: true, rate: '2',
      currency: 'USD', own_rate: '2500', count_children: false, applies_to_room: true, applies_to_services: false,
    });
  });

  it('shows the warnings of the server, and switches one off', async () => {
    const vat = { ...INFRA, id: 1, kind: 'VAT', code: 'VAT', name: 'VAT', rate: '15.00', is_percentage: true, per_person: false, currency: '', is_active: true, applies_to_services: true };
    serve({ '/taxes/': [vat, { ...INFRA, id: 2, rate: '2.00', is_active: true, count_children: false, own_rate: '2500.000000' }], '/taxes/advice/': {
      location: 'ZANZIBAR', suggestions: [], warnings: [{ text: 'VAT and hotel levy are both switched on. A hotel has to charge one or the other, never both. Switch one of them off.', values: {} }] } });
    api.patch.mockResolvedValue({ data: {} });
    render(<HotelTaxes propertyId={3} currency="TZS" canManage />);
    expect(await screen.findByText(/never both/)).toBeTruthy();
    expect(body()).toContain('15% · on everything');
    expect(body()).toContain('USD 2.00 for each guest and night · children do not count · 1 USD = 2,500 TZS');
    fireEvent.click(screen.getAllByRole('button', { name: 'Switch off' })[0]);
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith('/api/v1/properties/taxes/1/', { is_active: false }, undefined));
  });

  it('the list of a period', async () => {
    serve({ '/tax-list/': { currency: 'TZS', charges_total: '200000.00', tax_total: '54000.00', results: [
      { name: 'Hotel levy', rate: '12', taxable: '200000.00', amount: '24000.00', guest_nights: '' },
      { name: 'Infrastructure tax', rate: null, taxable: '0.00', amount: '30000.00', guest_nights: '6' }] } });
    render(<TaxList start="2026-12-01" end="2026-12-31" />);
    expect(await screen.findByText('Taxes charged')).toBeTruthy();
    for (const part of ['Hotel levy 12%', 'TZS 24,000', '6 guest nights', 'TZS 30,000', 'TZS 54,000']) expect(body()).toContain(part);
  });

  it('a bill names what its hotel uses, and how the tax per person was worked out', () => {
    const doc: any = {
      title: 'Invoice', number: 'I1', invoice_id: 1, status: '', date: '', due_date: '', folio_id: 1, folio_number: 'F', currency: 'TZS',
      hotel: { name: 'Mwezi', address: [], tin: '1', vrn: '2', zra_number: 'Z3' }, labels: { tin: 'TIN:', vrn: 'VRN:' },
      bill_to: { name: 'Ann', address: [] }, stay: null, lines: [], charges_total: '', discount_total: '', subtotal: '200000', second: null,
      taxes: [{ name: 'Infrastructure tax', rate: null, taxable: '0', amount: '30000',
        detail: { text: '{count} guest nights x {amount} ({rate})', values: { count: '6', amount: 'USD 2', rate: '1 USD = 2,500 TZS' } } }],
      tax_total: '30000', total: '230000', payments: [], paid: '0', refunded: '', balance: '230000', invoiced_total: '',
      fiscal_receipts: [{ number: 'V1', code: 'C', date: '', url: '', label: 'ZRA (VFMS) receipt no.:' }], not_fiscal: '',
    };
    const { container, rerender } = render(<InvoiceDocument doc={doc} />);
    const text = () => (container.textContent || '').replace(/ /g, ' ');
    for (const part of ['ZRA no.: Z3', 'Infrastructure tax: 6 guest nights x USD 2 (1 USD = 2,500 TZS)', 'ZRA (VFMS) receipt no.: V1']) expect(text()).toContain(part);
    rerender(<InvoiceDocument doc={doc} lang="sw" />);
    expect(text()).toContain('Kodi ya miundombinu: wageni kwa usiku 6 x USD 2');
    // the paper keeps its names whatever place the reader works in
    setPlace('ZANZIBAR');
    rerender(<InvoiceDocument doc={{ ...doc, fiscal_receipts: [{ number: 'T1', code: 'C', date: '', url: '' }] }} />);
    expect(text()).toContain('TRA receipt no.: T1');
  });

  it('asks about the nights before when the number of guests changes', async () => {
    serve({ '/reservations/7/': { id: 7, status: 'CHECKED_IN', adults: 2, children: 0, check_in_date: '2026-12-14', check_out_date: '2026-12-18', rooms: [], guest: {} },
      '/taxes/active/': { results: [{ per_person: true }] } });
    api.patch.mockResolvedValue({ data: {} });
    const { container } = render(<EditReservationPage />);
    await waitFor(() => expect(container.querySelector('input[type=number]')).toBeTruthy());
    expect(screen.queryByText('This number was right since the arrival')).toBeNull();
    fireEvent.change(container.querySelector('input[type=number]')!, { target: { value: '3' } });
    fireEvent.click(await screen.findByLabelText(/This number was right since the arrival/));
    fireEvent.click(button('Update Reservation'));
    await waitFor(() => expect(api.patch.mock.calls[0][1]).toMatchObject({ adults: 3, guests_since: 'arrival' }));
  });
});

describe('payroll', () => {
  const rates = (extra = {}) => ({
    id: null, valid_from: '2026-07-01', bands: [{ over: '0', rate: '0' }], nonresident_rate: '15', nonresident_after_pension: false,
    secondary_rate: '30', pension_employee_rate: '7', pension_employer_rate: '14', pension_base: 'GROSS', health_on: false,
    health_employee_rate: '3.5', health_employer_rate: '3.5', sdl_rate: '3', sdl_min_employees: 4, wcf_rate: '0', wcf_fixed_only: true,
    student_loan_rate: '15', note: '', created_by_name: '', created_at: null, confirmed_by_name: '', confirmed_at: null, place: 'ZANZIBAR', ...extra,
  });
  const settings = { working_days: '26', working_hours: '195', overtime_multiplier: '1.5', minimum_wage: null, sdl: 'AUTO' };

  it('the rates of Zanzibar: how sure they are, the ZSSF, no WCF', async () => {
    setPlace('ZANZIBAR');
    serve({ '/rates/': { current: null, results: [rates(), rates({ valid_from: '2025-07-01', sdl_rate: '4' })], may_confirm: true, other_place: false,
      certainty: [{ what: 'ZSSF', level: 'UNCLEAR', why: 'Ask.' }] }, '/settings/': settings });
    render(<RatesPage />);
    expect(await screen.findByText('How sure the suggested rates are')).toBeTruthy();
    expect(screen.getAllByText('Not clear, ask first')).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: /Confirm these rates/ })).toHaveLength(1);
    for (const part of ['ZSSF, employee7%', 'ZSSF, employer14%', 'Health fundSwitched off']) expect(body()).toContain(part);
    expect(body()).not.toMatch(/NSSF|WCF|mainland/);
    fireEvent.click(button(/New rates/));
    expect(screen.queryByLabelText('WCF, employer (%)')).toBeNull();
    fireEvent.change(screen.getByLabelText('The pension fund counts'), { target: { value: 'BASIC' } });
    fireEvent.click(screen.getByLabelText('The hotel pays into the health fund (ZHSF)'));
    fireEvent.click(button('Save rates'));
    await waitFor(() => expect(api.post.mock.calls[0][1]).toMatchObject({ pension_base: 'BASIC', health_on: true, health_employee_rate: '3.5', wcf_rate: '0' }));
  });

  it('rates of another place: says so, offers no confirmation, starts from the new suggestion', async () => {
    serve({ '/rates/': { current: 5, results: [rates({ id: 5, place: '', pension_employee_rate: '10' })], may_confirm: true, other_place: true,
      suggested: [rates()], certainty: [] }, '/settings/': settings });
    render(<RatesPage />);
    expect(await screen.findByText(/entered for another place/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Confirm these rates/ })).toBeNull();
    fireEvent.click(button(/New rates/));
    expect((screen.getByLabelText('NSSF, employee (%)') as HTMLInputElement).value).toBe('7');
  });

  it('a hotel whose place nobody has chosen is sent to the setting', async () => {
    mockUser.assigned_property.location = '';
    serve({ '/rates/': { current: null, results: [], may_confirm: true }, '/settings/': settings });
    render(<RatesPage />);
    expect(await screen.findByRole('link', { name: 'Property Settings' })).toHaveAttribute('href', '/property');
  });

  it('a list keeps the names of its pay runs, and names who is paid', async () => {
    setPlace('ZANZIBAR');
    serve({ '/runs/': [{ status: 'PAID', month: '2026-11-01', totals: { wcf: '0', health_employee: '3500' } }], '/reports/summary/': {
      kind: 'summary', title: 'Summary', period: '', note: '', currency: 'TZS', found: true, paid_to: 'Paid to the ZSSF. Ask your accountant by which day.',
      columns: [{ key: 'name', label: 'Employee', money: false }, { key: 'x', label: 'NSSF employee', money: true }], rows: [{ name: 'Asha', x: '1' }], totals: { x: '1' } } });
    render(<ReportsPage />);
    // the pay runs arrive and move the page to their month: the list is loaded once more
    expect(await screen.findByRole('button', { name: /Health fund/ })).toBeTruthy();
    await waitFor(() => expect(body()).toContain('Paid to the ZSSF.'));
    expect(body()).toContain('NSSF employee');   // made while the hotel was on the mainland
    expect(screen.queryByRole('button', { name: /WCF/ })).toBeNull();
  });

  it('a pay run has the words of its own place', async () => {
    const figures = { gross: '1', paye: '1', pension_employee: '1', health_employee: '35', net: '1', pension_employer: '2', sdl: '3', wcf: '0', health_employer: '35' };
    serve({ '/settings/': settings, '/runs/7/': { id: 7, month: '2026-11-01', status: 'APPROVED', currency: 'TZS', place: 'ZANZIBAR', sdl_applies: true, totals: figures,
      blockers: [], people: [], inputs: [], events: [], slips: [{ id: 9, name: 'Asha', number: '1', department: '', warnings: [], ...figures }] } });
    render(<RunPage />);
    expect(await screen.findByText('Payslips')).toBeTruthy();
    expect(body()).toContain('ZSSF');
    expect(screen.getAllByText('Health fund')).toHaveLength(2);
    expect(body()).not.toMatch(/NSSF|WCF/);
    expect(body()).toContain('Paid by the employerTZS 40');
  });
});
