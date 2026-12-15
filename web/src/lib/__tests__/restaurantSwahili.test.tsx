/** The restaurant's figures in the reports, and the connection in Swahili. */
import React from 'react';
import { act, render } from '@testing-library/react';
import InvoiceDocument from '@/components/InvoiceDocument';
import { RestaurantCard, RestaurantLine, receivedHint, receivedNote } from '@/components/billing/RestaurantFigures';
import { setLanguage, tServer } from '@/lib/i18n';

afterEach(() => act(() => setLanguage('en')));

describe('restaurant figures of a report', () => {
  it('are a line of their own, and the money received says what it includes', () => {
    const figures = { restaurant_charged: 12000, received_with_restaurant: true };
    const { container } = render(<><RestaurantCard figures={figures} /><RestaurantLine figures={figures} /></>);
    expect(container.textContent).toMatch(/Restaurant, charged to room.*12,000.*Not part of the hotel revenue.*12,000/);
    expect(receivedHint('X', figures)).toBe('Money received: X. Includes payments of bills with restaurant charges');
  });

  it('a hotel without them sees nothing', () => {
    const { container } = render(<><RestaurantCard figures={{}} /><RestaurantLine figures={{ restaurant_charged: null }} /></>);
    expect(container.textContent).toBe('');
    expect(receivedNote({})).toBeUndefined();
    expect(receivedHint('X', null)).toBe('Money received: X');
  });

  it('nothing is left on the bills: still a line, of zero', () => {
    expect(render(<RestaurantLine figures={{ restaurant_charged: 0 }} />).container.textContent).toContain('Restaurant, charged to room');
  });
});

describe('Swahili', () => {
  beforeEach(() => act(() => setLanguage('sw')));

  it('texts of the server with their values', () => {
    expect(tServer('Restaurant (The Grill), order A-7')).toBe('Mgahawa (The Grill), oda A-7');
    expect(tServer('Taken back: Restaurant (The Grill), order A-7')).toBe('Imeondolewa: Mgahawa (The Grill), oda A-7');
    expect(tServer("The hotel's own restaurant module has 2 open order(s). Have them paid or put on the bill first."))
      .toBe('Sehemu ya mgahawa ya hoteli ina oda 2 zilizo wazi. Zilipwe au ziwekwe kwenye bili kwanza.');
    expect(tServer('The restaurant (The Grill, Bar) still has open orders of this guest. Settle them there first, or confirm that the guest may leave.'))
      .toContain('Mgahawa (The Grill, Bar) bado una oda');
  });

  it('a restaurant line on the bill of a guest is in the language of the bill, not of the user', () => {
    const line = { date: '2026-12-15', description: 'Restaurant (The Grill), order A-7', quantity: '1', unit_price: '1.00', amount: '1.00',
      note: 'Tax included, charged by the restaurant.', words: { text: 'Restaurant ({name}), order {number}', values: { name: 'The Grill', number: 'A-7' } } };
    const doc: any = { title: 'Guest bill', currency: 'TZS', hotel: { name: 'H', address: [] }, bill_to: { name: 'A', address: [] }, stay: null,
      lines: [line], taxes: [], payments: [], fiscal_receipts: [], subtotal: '1.00', total: '1.00', paid: '0.00', balance: '1.00' };
    expect(render(<InvoiceDocument doc={doc} lang="en" />).container.textContent).toContain('Restaurant (The Grill), order A-7');
    const swahili = render(<InvoiceDocument doc={doc} lang="sw" />).container.textContent;
    expect(swahili).toContain('Mgahawa (The Grill), oda A-7');
    expect(swahili).toContain('Kodi imejumuishwa, imetozwa na mgahawa.');
  });
});
