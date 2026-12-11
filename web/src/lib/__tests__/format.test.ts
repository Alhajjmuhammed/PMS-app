import { apiErrorMessage, fieldErrors, formatMoney } from '../format';

describe('formatMoney', () => {
  it('always shows two decimals (toLocaleString() dropped cents)', () => {
    expect(formatMoney(10)).toBe('$10.00');
    expect(formatMoney(10.5)).toBe('$10.50');
    expect(formatMoney('1234.5')).toBe('$1,234.50');
  });

  it('handles negatives, null and garbage', () => {
    expect(formatMoney(-5)).toBe('-$5.00');
    expect(formatMoney(null)).toBe('$0.00');
    expect(formatMoney('abc')).toBe('$0.00');
  });

  it('uses an ISO currency when given', () => {
    expect(formatMoney(5, 'EUR')).toBe('€5.00');
  });

  it('falls back to $ on an unknown currency code', () => {
    expect(formatMoney(5, 'NOT_A_CODE')).toBe('$5.00');
  });
});

describe('apiErrorMessage', () => {
  it('shows field validation errors instead of raw JSON', () => {
    expect(apiErrorMessage({ amount: ['Ensure this value is greater than or equal to 0.01.'] }, 'Payment failed'))
      .toBe('amount: Ensure this value is greater than or equal to 0.01.');
  });

  it('prefers error / detail', () => {
    expect(apiErrorMessage({ error: 'Folio is closed' }, 'x')).toBe('Folio is closed');
    expect(apiErrorMessage({ detail: 'Not found.' }, 'x')).toBe('Not found.');
  });

  it('shows non_field_errors without a prefix', () => {
    expect(apiErrorMessage({ non_field_errors: ['Bad'] }, 'x')).toBe('Bad');
  });

  it('uses the fallback for empty bodies', () => {
    expect(apiErrorMessage(undefined, 'Payment failed')).toBe('Payment failed');
    expect(apiErrorMessage({}, 'Payment failed')).toBe('Payment failed');
  });

  it('fieldErrors maps fields to messages', () => {
    expect(fieldErrors({ amount: ['A', 'B'], card_last_four: 'C', error: 'x' }))
      .toEqual({ amount: 'A B', card_last_four: 'C' });
  });
});
