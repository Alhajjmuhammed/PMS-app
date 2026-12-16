/** Own payslips: the list, one payslip, and both in Swahili. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import PayslipListScreen from '../payroll/PayslipListScreen';
import PayslipDetailScreen from '../payroll/PayslipDetailScreen';
import { setUserLanguage } from '../../i18n';

const mockApi = { mySlips: jest.fn(), mySlip: jest.fn() };
jest.mock('../../services/apiServices', () => ({
  payrollApi: { mySlips: () => mockApi.mySlips(), mySlip: (id: number) => mockApi.mySlip(id) },
}));
jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));

const slip = {
  id: 4, year: 2026, month: 'November', currency: 'TZS', gross: '612000.00', net: '550800.00', taxable: '550800.00',
  total_deductions: '61200.00', paid_on: '2026-11-30', reference: 'TRX 1', pay_method: 'Cash', account: '',
  employee: { name: 'Asha Juma', number: '001', job_title: 'Cook', department: '', tin: '', nssf_number: '', student_loan_number: '' },
  earnings: [{ label: 'Overtime', name: '', note: '{hours} hours x {times}', values: { hours: '4', times: '1.5' }, amount: '12000.00' },
    { label: '', name: 'Housing', note: '', values: {}, amount: '600000.00' }],
  deductions: [{ label: 'NSSF', name: '', note: '{rate}%', values: { rate: '10' }, amount: '61200.00' }], employer: [],
};

let tree: any;
let client: QueryClient;
const show = async (node: React.ReactNode) => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  await act(async () => {
    tree = renderer.create(<QueryClientProvider client={client}><PaperProvider>{node}</PaperProvider></QueryClientProvider>);
  });
  await act(async () => { await jest.advanceTimersByTimeAsync(50); });
};
const texts = () => {
  const out: string[] = [];
  const walk = (n: any): void => {
    if (typeof n === 'string') out.push(n);
    else if (Array.isArray(n)) n.forEach(walk);
    else if (n) walk(n.children);
  };
  walk(tree.toJSON());
  return out.join('|');
};

beforeEach(() => { jest.useFakeTimers(); setUserLanguage('en'); });
afterEach(() => { act(() => tree.unmount()); client.clear(); jest.useRealTimers(); setUserLanguage('en'); });

it('lists the own payslips and opens one', async () => {
  mockApi.mySlips.mockResolvedValue({ data: [{ id: 4, month: '2026-11-01', net: '550800.00', currency: 'TZS', paid_on: '2026-11-30' }] });
  const navigate = jest.fn();
  await show(<PayslipListScreen navigation={{ navigate }} />);
  expect(texts()).toContain('November 2026|Paid on 30 Nov 2026|Net pay|TZS 550,800');
  act(() => { tree.root.findAll((n: any) => typeof n.props.onPress === 'function')[0].props.onPress(); });
  expect(navigate).toHaveBeenCalledWith('PayslipDetail', { id: 4 });
});

it('says when there is none yet, and when they cannot be loaded', async () => {
  mockApi.mySlips.mockResolvedValue({ data: [] });
  await show(<PayslipListScreen navigation={{}} />);
  expect(texts()).toContain('No payslips yet.');
  act(() => tree.unmount());
  mockApi.mySlips.mockRejectedValue(new Error('x'));
  await show(<PayslipListScreen navigation={{}} />);
  expect(texts()).toContain('Your payslips could not be loaded.');
});

it('shows a payslip with the words of the printed one', async () => {
  mockApi.mySlip.mockResolvedValue({ data: slip });
  setUserLanguage('sw');
  await show(<PayslipDetailScreen route={{ params: { id: 4 } }} />);
  expect(mockApi.mySlip).toHaveBeenCalledWith(4);
  for (const words of ['Novemba 2026', 'Malipo halisi|TZS 550,800', 'Saa za ziada|saa 4 x 1.5|TZS 12,000', 'Housing|TZS 600,000',
    'Jumla ya makato|TZS 61,200', 'Fedha taslimu', 'Asha Juma']) expect(texts()).toContain(words);
  expect(texts()).not.toContain('HESLB');   // nothing to show: no empty rows
  expect(texts()).not.toContain('Net pay');
});

it('shows a salary agreed in another currency with the rate and the shillings', async () => {
  mockApi.mySlip.mockResolvedValue({ data: {
    ...slip, rates: ['1 USD = 2,600 TZS'],
    agreed: [{ label: 'Basic pay', name: '', per: 'per month', note: '', values: {}, currency: 'USD', amount: '1000.00', shillings: '2600000' }],
  } });
  await show(<PayslipDetailScreen route={{ params: { id: 4 } }} />);
  for (const words of ['Agreed in another currency', 'Basic pay · per month|USD 1,000.00\n= TZS 2,600,000', 'Exchange rate:|1 USD = 2,600 TZS']) {
    expect(texts()).toContain(words);
  }
});
