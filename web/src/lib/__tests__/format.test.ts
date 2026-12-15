import { apiErrorMessage, fieldErrors, currencyChoices, formatMoney, moneyOrDash, setPropertyCurrency } from '../format';

describe('formatMoney', () => {
  afterEach(() => setPropertyCurrency(null));

  it("uses the property's currency; shillings have no decimals", () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(150000)).toBe('TZS 150,000');
    expect(formatMoney('150000.00')).toBe('TZS 150,000');
    expect(formatMoney(1234.5)).toBe('TZS 1,235');
    expect(moneyOrDash('99.00')).toBe('TZS 99');
    expect(moneyOrDash(null)).toBe('—');
  });

  it('always shows two decimals for other currencies', () => {
    setPropertyCurrency('USD');
    expect(formatMoney(10)).toBe('USD 10.00');
    expect(formatMoney('1234.5')).toBe('USD 1,234.50');
  });

  it("a record's own currency wins", () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(5, 'EUR')).toBe('EUR 5.00');
  });

  it('no currency known: the plain number, never a guessed "$"', () => {
    expect(formatMoney(5)).toBe('5.00');
  });

  it('handles negatives, null and garbage', () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(-5000)).toBe('-TZS 5,000');
    expect(formatMoney(0.44)).toBe('TZS 0.44');
    expect(formatMoney(-0.001)).toBe('TZS 0.00');
    expect(formatMoney(null)).toBe('TZS 0');
    expect(formatMoney('abc')).toBe('TZS 0');
  });

  it('keeps a currency that is not in the list selectable', () => {
    expect(currencyChoices('TZS')).toContain('TZS');
    expect(currencyChoices('CHF')[0]).toBe('CHF');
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
