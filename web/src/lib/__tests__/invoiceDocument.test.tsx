import React from 'react';
import { render, screen } from '@testing-library/react';
import InvoiceDocument, { BillDocument } from '@/components/InvoiceDocument';

const DOC: BillDocument = {
  title: 'Invoice', number: 'INV-KIL-000012', invoice_id: 4, status: 'ISSUED', date: '2026-12-15', due_date: '',
  folio_id: 9, folio_number: 'F-9', currency: 'TZS',
  hotel: {
    name: 'Kilimani Hotel', address: ['Plot 5', 'Arusha, Tanzania'], phone: '+255 27 000', email: 'a@b.test',
    tin: '100-200-300', vrn: '40-1-A',
  },
  bill_to: { name: 'Acme Ltd', address: ['PO Box 1'], tin: '999', guest: 'Ann Lee' },
  stay: { rooms: ['101', '102'], check_in: '2026-12-13', check_out: '2026-12-15', confirmation_number: 'C1' },
  lines: [{ date: '2026-12-13', description: 'Night 1', quantity: '1', unit_price: '100000.00', amount: '100000.00' }],
  charges_total: '', discount_total: '', subtotal: '100000.00', second: null, refunded: '',
  taxes: [{ name: 'VAT', rate: '18', taxable: '100000.00', amount: '18000.00' }],
  tax_total: '18000.00', total: '118000.00',
  payments: [{ date: '2026-12-15 10:00', method: 'Cash', reference: 'R1', amount: '18000.00', status: '', counts: true, refund: false, received: null }],
  paid: '18000.00', balance: '100000.00', invoiced_total: '',
  fiscal_receipts: [], not_fiscal: 'This is not a fiscal receipt.',
};

describe('InvoiceDocument', () => {
  it('prints hotel, guest, lines, taxes, payments and balance in the currency of the bill', () => {
    const { container } = render(<InvoiceDocument doc={DOC} />);
    const text = (container.textContent || '').replace(/\u00a0/g, ' ');
    for (const part of ['Kilimani Hotel', 'Plot 5', 'TIN: 100-200-300', 'VRN: 40-1-A', 'Invoice no.: INV-KIL-000012',
      'Acme Ltd', 'Guest: Ann Lee', 'Room: 101, 102', 'Night 1', 'TZS 100,000', 'VAT 18% on TZS 100,000', 'TZS 18,000',
      'TZS 118,000', 'Balance due']) expect(text).toContain(part);
    expect(text).not.toContain('Due date');
    expect(text).not.toContain('Total tax');   // one tax only: no second line saying the same
  });

  it('shows the second currency, discounts, refunds and voided payments', () => {
    const pay = { date: '2026-12-15 10:00', method: 'Cash', reference: '', status: '', counts: true, refund: false, received: null };
    const got = { currency: 'USD', rate_text: '1 USD = 2,500 TZS' };
    const { container } = render(<InvoiceDocument doc={{
      ...DOC, charges_total: '120000.00', discount_total: '-20000.00', paid: '25000.00', refunded: '25000.00', balance: '93000.00',
      second: { ...got, total: '47.20', balance: '37.20' },
      payments: [
        { ...pay, amount: '50000.00', received: { ...got, amount: '20.00' } },
        { ...pay, amount: '-25000.00', refund: true, received: { ...got, amount: '-10.00' } },
        { ...pay, amount: '7000.00', status: 'Voided', counts: false },
      ],
    }} />);
    const text = (container.textContent || '').replace(/\u00a0/g, ' ');
    for (const part of ['Charges' + 'TZS 120,000', 'Discount-TZS 20,000', 'Total in USD (1 USD = 2,500 TZS)USD 47.20',
      'PaidTZS 50,000', 'Refunded-TZS 25,000', 'Balance dueTZS 93,000', 'In USDUSD 37.20',
      'Received USD 20.00 (1 USD = 2,500 TZS)', 'Refund · CashGiven back USD 10.00', 'Cash (Voided)']) expect(text).toContain(part);
    expect(screen.getByText(/7,000/).className).toContain('line-through');
  });

  it('prints the method in Swahili and leaves the name of the company', () => {
    const { container } = render(<InvoiceDocument lang="sw" doc={{
      ...DOC, payments: [{ ...DOC.payments[0], method: 'City Ledger · Acme Ltd' }],
    }} />);
    expect(container.textContent).toContain('Deni la kampuni · Acme Ltd');
  });

  it('restaurant charges say that the tax is included and who gives the receipt', () => {
    const note = 'Tax included, charged by the restaurant.';
    const receipt = 'Fiscal receipt for the restaurant charges: issued by the restaurant.';
    const { container } = render(<InvoiceDocument doc={{ ...DOC, restaurant_receipt: receipt, lines: [{ ...DOC.lines[0], note }] }} />);
    expect(container.textContent).toContain(note);
    expect(container.textContent).toContain(receipt);
    expect(render(<InvoiceDocument doc={DOC} />).container.textContent).not.toContain('restaurant');
  });

  it('a credit is what the hotel owes', () => {
    const { container } = render(<InvoiceDocument doc={{ ...DOC, balance: '-5000.00' }} />);
    expect((container.textContent || '').replace(/\u00a0/g, ' ')).toContain('The hotel owes the guestTZS 5,000');
  });

  it('says it is not a fiscal receipt until a TRA receipt is recorded', () => {
    const { container, rerender } = render(<InvoiceDocument doc={DOC} />);
    expect((container.textContent || '').replace(/\u00a0/g, ' ')).toContain('This is not a fiscal receipt.');
    expect((container.textContent || '').replace(/\u00a0/g, ' ')).not.toContain('TRA receipt');
    rerender(<InvoiceDocument doc={{
      ...DOC, not_fiscal: '', fiscal_receipts: [{ number: '77', code: 'AB1', date: '2026-12-15 10:00', url: '' }],
    }} />);
    expect((container.textContent || '').replace(/\u00a0/g, ' ')).toContain('TRA receipt no.: 77');
    expect((container.textContent || '').replace(/\u00a0/g, ' ')).not.toContain('not a fiscal receipt');
  });

  it('leaves empty details out', () => {
    const { container } = render(<InvoiceDocument doc={{
      ...DOC, title: 'Guest bill', number: '', hotel: { name: 'Kilimani Hotel', address: [] },
      bill_to: { name: 'Ann Lee', address: [] }, stay: null, taxes: [], payments: [], lines: [],
    }} />);
    const text = (container.textContent || '').replace(/\u00a0/g, ' ');
    for (const part of ['Phone', 'Email', 'TIN', 'VRN', 'no.:', 'Guest:', 'Stay', 'Payments']) expect(text).not.toContain(part);
    expect(screen.getByText('No charges')).toBeTruthy();
  });
});
