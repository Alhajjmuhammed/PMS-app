/** Payroll pages: what is shown to whom, what is sent, and the words of the payslip. */
import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

jest.mock('@/lib/api', () => ({
  __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}));
jest.mock('@/components/Layout', () => ({ __esModule: true, default: ({ children }: any) => <div>{children}</div> }));
const mockPush = jest.fn();
jest.mock('next/navigation', () => ({
  useParams: () => ({ id: '7' }), usePathname: () => '/payroll', useRouter: () => ({ push: mockPush }),
}));
let mockCodes: string[] = [];
jest.mock('@/contexts/AuthContext', () => ({
  useAuth: () => ({ user: { assigned_property: { name: 'Kilima' } } }),
  usePermissions: () => ({ can: (c: string) => mockCodes.includes(c) }),
}));

import RunPage from '@/app/payroll/runs/[id]/page';
import EmployeesPage from '@/app/payroll/employees/page';
import RatesPage from '@/app/payroll/rates/page';
import PayslipDocument, { PayslipDoc } from '@/components/payroll/PayslipDocument';
import realApi from '@/lib/api';
import { setLanguage } from '@/lib/i18n';
import { monthName, warning } from '@/lib/payroll';

const api = realApi as unknown as Record<'get' | 'post' | 'put' | 'patch' | 'delete', jest.Mock>;
const body = () => (document.body.textContent || '').replace(/ /g, ' ');
const button = (name: string | RegExp) => screen.queryByRole('button', { name });
const ALL = ['payroll.view', 'payroll.employees', 'payroll.run', 'payroll.approve', 'payroll.pay', 'payroll.rates'];

const figures = {
  gross: '600000', taxable: '540000', paye: '24000', pension_employee: '60000', student_loan: '0', advances: '0', other_deductions: '0',
  total_deductions: '84000', net: '516000', pension_employer: '60000', sdl: '0', wcf: '3000',
};
const run = (extra = {}) => ({
  id: 7, month: '2026-11-01', status: 'CALCULATED', currency: 'TZS', sdl_applies: false, totals: figures, approved_by_name: '',
  paid_on: null, paid_method: '', paid_reference: '', outdated: false, blockers: [], may_reopen: false,
  people: [{ employee: 1, name: 'Asha Juma', number: '001', basis: 'MONTHLY' }, { employee: 2, name: 'Juma Ally', number: '002', basis: 'DAILY' }],
  inputs: [{ employee: 2, units: '0.00', overtime_hours: '0.00', overtime_multiplier: null, absent_days: '0.0', service_charge: '0.00' }],
  slips: [{ id: 9, employee: 1, name: 'Asha Juma', number: '001', department: '', warnings: [], ...figures }],
  events: [{ action: 'CREATED', reason: '', by_name: 'Neema', at: '2026-11-25T08:00:00Z' }], ...extra,
});
const serveRun = (data: any) => api.get.mockImplementation((url: string) => Promise.resolve({
  data: url.endsWith('/settings/') ? { overtime_multiplier: '1.50' } : url.endsWith('/payments/')
    ? { results: [{ number: '001', name: 'Asha Juma', method: 'Bank transfer', bank_name: 'CRDB', account: '0150', amount: '516000.00' }] } : data,
}));

beforeEach(() => { jest.clearAllMocks(); mockCodes = [...ALL]; setLanguage('en'); });

it('names months and fills in the values of a warning', () => {
  expect(monthName('2026-11-01')).toBe('November 2026');
  const missing = { level: 'check' as const, text: 'Missing: {what}.', values: { what: 'TIN, bank account' } };
  expect(warning(missing)).toBe('Missing: TIN, bank account.');
  setLanguage('sw');
  expect(monthName('2026-11-01')).toBe('Novemba 2026');
  expect(warning(missing)).toBe('Hakuna: TIN, akaunti ya benki.');
});

it('sends only what was typed, then calculates', async () => {
  serveRun(run({ status: 'DRAFT', slips: [], totals: {} }));
  api.put.mockResolvedValue({ data: run({ status: 'DRAFT', slips: [], totals: {} }) });
  api.post.mockResolvedValue({ data: run() });
  render(<RunPage />);
  fireEvent.change(await screen.findByLabelText('Overtime hours, Asha Juma'), { target: { value: '8' } });
  expect(screen.queryByLabelText('Days worked, Asha Juma')).toBeNull();
  expect((screen.getByLabelText('Days worked, Juma Ally') as HTMLInputElement).value).toBe('0');   // 0 days is not "nothing typed"
  fireEvent.click(button('Calculate')!);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/v1/payroll/runs/7/calculate/'));
  expect(api.put.mock.calls[0][1].rows).toEqual([
    { employee: 1, units: null, absent_days: '0', overtime_hours: '8', overtime_multiplier: null, service_charge: '0' },
    { employee: 2, units: '0', absent_days: '0', overtime_hours: '0', overtime_multiplier: null, service_charge: '0' },
  ]);
  expect(await screen.findByRole('button', { name: 'Approve' })).toBeTruthy();
});

it.each([
  ['something changed', { outdated: true }], ['the rates are not confirmed', { blockers: ['The owner must confirm.'] }],
  ['a payslip has an error', { slips: [{ ...run().slips[0], warnings: [{ level: 'stop', text: 'The deductions are more than the pay.', values: {} }] }] }],
])('offers no approval when %s', async (_why, extra) => {
  serveRun(run(extra));
  render(<RunPage />);
  await screen.findByText('This month');
  expect(button('Approve')).toBeNull();
});

it('asks before the approval and shows the refusal of the server', async () => {
  serveRun(run());
  api.post.mockRejectedValue({ response: { status: 409, data: { error: 'This pay run is already approved.' } } });
  render(<RunPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Approve' }));
  expect(api.post).not.toHaveBeenCalled();
  expect(body()).toContain('1 employee, net pay TZS 516,000.');
  fireEvent.click(screen.getAllByRole('button', { name: 'Approve' })[1]);
  expect(await screen.findByText('This pay run is already approved.')).toBeTruthy();
});

it('shows buttons by permission', async () => {
  mockCodes = ['payroll.view'];
  serveRun(run());
  render(<RunPage />);
  await screen.findByText('This month');
  for (const name of ['Approve', /Calculate/, 'Delete', 'Save', 'Share service charge']) expect(button(name)).toBeNull();
  expect((screen.getByLabelText('Overtime hours, Asha Juma') as HTMLInputElement).disabled).toBe(true);
});

it('says that a payment list moves no money', async () => {
  serveRun(run({ status: 'APPROVED', people: [], approved_by_name: 'Neema' }));
  render(<RunPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Payment list' }));
  expect(await screen.findByText(/This list does not move any money/)).toBeTruthy();
  expect(body()).toContain('Bank transfer · CRDB · 0150');
  expect(button('Reopen')).toBeNull();     // only the owner
});

it('prints all payslips as one PDF, also before the approval and in the chosen language', async () => {
  serveRun(run());
  (URL as any).createObjectURL = jest.fn(() => 'blob:x');
  (URL as any).revokeObjectURL = jest.fn();
  render(<RunPage />);
  fireEvent.change(await screen.findByLabelText('Language'), { target: { value: 'sw' } });
  fireEvent.click(button('Print all payslips')!);
  await waitFor(() => expect(api.get).toHaveBeenCalledWith('/api/v1/payroll/runs/7/payslips/', { params: { lang: 'sw' }, responseType: 'blob' }));
});

it('is in Swahili for people who use Swahili, also the refusal of the server', async () => {
  setLanguage('sw');
  serveRun(run({ slips: [{ ...run().slips[0], warnings: [{ level: 'check', text: 'There is nothing to pay.', values: {} }] }] }));
  api.post.mockRejectedValue({ response: { status: 409, data: { error: 'The pay run of November 2026 is already approved.' } } });
  render(<RunPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Idhinisha' }));
  expect(body()).toContain('Novemba 2026');
  expect(body()).toContain('Hakuna cha kulipa.');
  fireEvent.click(screen.getAllByRole('button', { name: 'Idhinisha' })[1]);
  expect(await screen.findByText('Malipo ya Novemba 2026 tayari yameidhinishwa.')).toBeTruthy();
});

it('adds an employee with the first salary', async () => {
  api.get.mockImplementation((url: string) => Promise.resolve({
    data: url.endsWith('/options/') ? { departments: [{ id: 3, name: 'Kitchen' }], users: [] } : url.endsWith('/5/')
      ? { id: 5, name: 'Asha', salaries: [], items: [], loans: [], salary: null } : [],
  }));
  api.post.mockResolvedValue({ data: { id: 5 } });
  render(<EmployeesPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Add employee' }));
  fireEvent.change(screen.getByLabelText('Full name *'), { target: { value: 'Asha' } });
  fireEvent.change(screen.getByLabelText('Department'), { target: { value: '3' } });
  fireEvent.change(screen.getByLabelText('Amount in TZS *'), { target: { value: '600000' } });
  fireEvent.click(screen.getByLabelText(/Not a tax resident/));
  fireEvent.submit(document.getElementById('slideover-form')!);
  await waitFor(() => expect(api.post).toHaveBeenCalled());
  const [url, sent] = api.post.mock.calls[0];
  expect(url).toBe('/api/v1/payroll/employees/');
  expect(sent).toMatchObject({ name: 'Asha', department: '3', user: null, end_date: null, is_resident: false, first_salary: { basis: 'MONTHLY', amount: '600000' } });
  expect(sent).not.toHaveProperty('nonresident');
});

it('asks again when the first day is in an approved month', async () => {
  api.get.mockImplementation((url: string) => Promise.resolve({
    data: url.endsWith('/options/') ? { departments: [], users: [] } : url.endsWith('/5/')
      ? { id: 5, name: 'Asha', salaries: [], items: [], loans: [], salary: null } : [],
  }));
  const error = 'Pay is already approved up to November 2026, so this employee is not in it. Days worked until then are not paid by themselves: after saving, add what is owed as a single payment under "Allowances and deductions".';
  api.post.mockRejectedValueOnce({ response: { status: 409, data: { error, code: 'approved_month' } } });
  setLanguage('sw');
  render(<EmployeesPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Ongeza mfanyakazi' }));
  const form = document.getElementById('slideover-form')!;
  const send = () => fireEvent.submit(form);
  send();
  await screen.findByText(/imeshaidhinishwa hadi Novemba 2026/);
  expect(api.post.mock.calls[0][1]).not.toHaveProperty('confirm');
  expect(button('Hifadhi hata hivyo')).toBeTruthy();
  // another change: the question is open again
  fireEvent.change(document.getElementById('pay-name')!, { target: { value: 'Asha' } });
  expect(button('Hifadhi hata hivyo')).toBeNull();
  api.post.mockRejectedValueOnce({ response: { status: 409, data: { error, code: 'approved_month' } } });
  send();
  await screen.findByText(/imeshaidhinishwa hadi Novemba 2026/);
  api.post.mockResolvedValue({ data: { id: 5 } });
  send();
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(3));
  expect(api.post.mock.calls.map(([, sent]) => sent.confirm)).toEqual([undefined, undefined, true]);
});

const rates = (id: number | null) => ({
  id, valid_from: '2025-07-01', bands: [{ over: '0', rate: '0' }, { over: '270000', rate: '8' }], nonresident_rate: '15', nonresident_after_pension: false,
  secondary_rate: '30', pension_employee_rate: '10', pension_employer_rate: '10', sdl_rate: '3.5', sdl_min_employees: 10, wcf_rate: '0.5',
  wcf_fixed_only: true, student_loan_rate: '15', note: '', created_by_name: '', created_at: null, confirmed_by_name: '', confirmed_at: null,
});
const serveRates = (results: any[], may_confirm = true) => api.get.mockImplementation((url: string) => Promise.resolve({
  data: url.endsWith('/rates/') ? { current: results[0]?.id ?? null, results, may_confirm }
    : { working_days: '26.0', working_hours: '195.0', overtime_multiplier: '1.50', minimum_wage: null, sdl: 'AUTO' },
}));

it('asks to check the rates and lets the owner confirm the suggested ones', async () => {
  serveRates([rates(null)]);
  api.post.mockResolvedValue({ data: {} });
  render(<RatesPage />);
  expect(await screen.findByText('Check these rates with your accountant before the first pay run.')).toBeTruthy();
  expect(body()).toContain('TZS 0 to TZS 270,0000%Above TZS 270,0008%');
  fireEvent.click(button('Confirm these rates')!);
  fireEvent.click(button('Yes, I checked them')!);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith('/api/v1/payroll/rates/confirm/'));
});

it('suggests nothing for Zanzibar and confirms nothing without the owner', async () => {
  serveRates([], false);
  const { unmount } = render(<RatesPage />);
  expect(await screen.findByText('No rates yet.')).toBeTruthy();
  unmount();
  serveRates([rates(4)], false);
  render(<RatesPage />);
  await screen.findByText(/Not confirmed by the owner/);
  expect(button('Confirm these rates')).toBeNull();
});

it('prints the payslip in the chosen language', () => {
  const doc: PayslipDoc = {
    id: 9, run: 7, status: 'CALCULATED', final: false, year: 2026, month: 'November', currency: 'TZS', hotel: { name: 'Kilima', address: ['Moshi'] },
    employee: { name: 'Asha Juma', number: '001', job_title: 'Cook', department: '', tin: '', nssf_number: '', student_loan_number: '' },
    pay_method: 'Cash', account: '', gross: '612000', taxable: '550800', total_deductions: '61200', net: '550800', paid_on: '', reference: '',
    earnings: [{ label: 'Overtime', name: '', note: '{hours} hours x {times}', values: { hours: '4', times: '1.5' }, amount: '12000' },
      { label: '', name: 'Housing', note: '', values: {}, amount: '600000' }],
    deductions: [{ label: 'NSSF', name: '', note: '{rate}%', values: { rate: '10' }, amount: '61200' }], employer: [],
  };
  const { rerender } = render(<PayslipDocument doc={doc} lang="en" />);
  expect(body()).toContain('Overtime4 hours x 1.5TZS 12,000');
  expect(body()).toContain('This pay is not approved yet.');
  rerender(<PayslipDocument doc={doc} lang="sw" />);
  for (const word of ['Hati ya mshahara', 'Novemba 2026', 'Saa za ziadasaa 4 x 1.5', 'Housing', 'Malipo halisiTZS 550,800', 'Fedha taslimu']) {
    expect(body()).toContain(word);
  }
  expect(body()).not.toContain('Net pay');
});
