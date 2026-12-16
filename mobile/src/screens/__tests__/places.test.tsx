/** A hotel in Zanzibar or another country: the app uses the names the server sends, else those of the mainland. */
import React from 'react';
import renderer, { act } from 'react-test-renderer';
import { PaperProvider } from 'react-native-paper';
import { InvoiceHotel } from '../../components/InvoiceHotel';
import { setUserLanguage, t, tServer } from '../../i18n';

jest.mock('@expo/vector-icons/MaterialCommunityIcons', () => ({ __esModule: true, default: () => null }));

const show = (doc: any) => {
  let tree: any;
  act(() => { tree = renderer.create(<PaperProvider><InvoiceHotel doc={doc} /></PaperProvider>); });
  const out: string[] = [];
  const walk = (n: any): void => {
    if (typeof n === 'string') out.push(n);
    else if (Array.isArray(n)) n.forEach(walk);
    else if (n) { walk(n.children); out.push('|'); }
  };
  walk(tree.toJSON());
  act(() => tree.unmount());
  return out.join('');
};
const receipt = { number: 'V1', code: 'C9', date: '2026-12-16' };
const doc = {
  hotel: { name: 'Mwezi', tin: '1', vrn: '2', zra_number: 'Z3' }, bill_to: { name: 'Ann', tin: '9' },
  labels: { tin: 'TIN:', vrn: 'VRN:' }, fiscal_receipts: [{ ...receipt, label: 'ZRA (VFMS) receipt no.:' }], not_fiscal: '',
};

afterEach(() => setUserLanguage('en'));

it('names the receipt and the numbers as the bill does', () => {
  const text = show(doc);
  for (const part of ['TIN: 1|', 'VRN: 2|', 'ZRA no.: Z3|', 'TIN: 9|', 'ZRA (VFMS) receipt no.: V1 · Verification code: C9']) expect(text).toContain(part);
  expect(text).not.toContain('TRA');
  setUserLanguage('sw');
  expect(show(doc)).toContain('Namba ya risiti ya ZRA (VFMS): V1 · Namba ya uthibitisho: C9');
  expect(show({ ...doc, labels: { tin: 'Tax number:', vrn: 'VAT number:' } })).toContain('Namba ya mlipakodi: 1|');
});

it('a mainland bill, or one of an older server, is as it was', () => {
  const old = { ...doc, labels: undefined, hotel: { ...doc.hotel, zra_number: undefined }, fiscal_receipts: [receipt] };
  expect(show(old)).toContain('TIN: 1|');
  expect(show(old)).toContain('TRA receipt no.: V1 · Verification code: C9 · 2026-12-16');
  expect(show(old)).not.toContain('ZRA');
});

it('has Swahili words for the tax per person', () => {
  setUserLanguage('sw');
  expect(t('{count} guest nights x {amount} ({rate})', { count: 6, amount: 'USD 2', rate: '1 USD = 2,500 TZS' })).toBe('wageni kwa usiku 6 x USD 2 (1 USD = 2,500 TZS)');
  expect(tServer('Guests 3 instead of 2: 2026-12-16 - Room 101')).toBe('Wageni 3 badala ya 2: 2026-12-16 - Chumba 101');
});
