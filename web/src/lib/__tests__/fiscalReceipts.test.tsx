import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';

let perms = new Set<string>();
jest.mock('@/contexts/AuthContext', () => ({
  usePermissions: () => ({
    can: (c: string) => perms.has(c),
    canAny: (...cs: string[]) => cs.some((c) => perms.has(c)),
  }),
}));
const mockApi = { get: jest.fn(), post: jest.fn(), patch: jest.fn() };
jest.mock('@/lib/api', () => ({ __esModule: true, get default() { return mockApi; } }));

// eslint-disable-next-line import/first
import FiscalReceipts, { changedText } from '@/components/FiscalReceipts';

const RECEIPT = {
  id: 3, receipt_number: '12345', verification_code: 'ABC1', receipt_date: '2026-12-01', receipt_time: '10:30:00',
  verification_url: 'https://verify.example.test/ABC1', is_removed: false,
  changes: [{ action: 'Recorded', before: {}, after: {}, reason: '', by_name: 'Ann Lee', at: '2026-12-01T08:00:00Z' }],
};

beforeEach(() => {
  mockApi.get.mockReset().mockResolvedValue({ data: [RECEIPT] });
  mockApi.post.mockReset().mockResolvedValue({ data: {} });
  mockApi.patch.mockReset().mockResolvedValue({ data: {} });
});

it('viewers see the receipt and who recorded it, without buttons', async () => {
  perms = new Set(['billing.view']);
  render(<FiscalReceipts folioId={9} />);
  expect(await screen.findByText('12345')).toBeTruthy();
  expect(screen.getByText(/Recorded by Ann Lee/)).toBeTruthy();
  expect(screen.queryByRole('button')).toBeNull();
});

it('whoever settles bills records one, but cannot correct', async () => {
  perms = new Set(['billing.view', 'billing.close']);
  render(<FiscalReceipts folioId={9} />);
  await screen.findByText('12345');
  expect(screen.queryByLabelText('Correct')).toBeNull();
  fireEvent.click(screen.getByText('Record TRA receipt'));
  const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  type(/Receipt no/, '77');
  type(/Verification code/, 'X9');
  type(/^Date/, '2026-12-02');
  type(/^Time/, '09:05');
  fireEvent.submit(document.getElementById('slideover-form')!);
  await waitFor(() => expect(mockApi.post).toHaveBeenCalledWith('/api/v1/billing/folios/9/fiscal-receipts/', {
    receipt_number: '77', verification_code: 'X9', receipt_date: '2026-12-02', receipt_time: '09:05', verification_url: '',
  }));
});

it('a correction sends the reason', async () => {
  perms = new Set(['billing.view', 'billing.fiscal_correct']);
  render(<FiscalReceipts folioId={9} />);
  fireEvent.click(await screen.findByLabelText('Correct'));
  fireEvent.change(screen.getByLabelText(/Receipt no/), { target: { value: '54321' } });
  fireEvent.change(screen.getByLabelText(/What was wrong/), { target: { value: 'Typed wrong' } });
  fireEvent.submit(document.getElementById('slideover-form')!);
  await waitFor(() => expect(mockApi.patch).toHaveBeenCalledWith('/api/v1/billing/fiscal-receipts/3/',
    expect.objectContaining({ receipt_number: '54321', receipt_time: '10:30', reason: 'Typed wrong' })));
});

it('says what a correction changed', () => {
  expect(changedText({ receipt_number: '1', receipt_date: 'a' }, { receipt_number: '2', receipt_date: 'a' }))
    .toBe('Receipt no.: 1 → 2');
});
