import { apiErrorMessage, fieldErrors, currencyChoices, formatMoney, moneyOrDash, setPropertyCurrency } from '../format';

describe('formatMoney', () => {
  afterEach(() => setPropertyCurrency(null));

  it("uses the property's currency; shillings have no decimals", () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(150000)).toBe('TZS\u00a0150,000');
    expect(formatMoney('150000.00')).toBe('TZS\u00a0150,000');
    expect(formatMoney(1234.5)).toBe('TZS\u00a01,235');
    expect(moneyOrDash('99.00')).toBe('TZS\u00a099');
    expect(moneyOrDash(null)).toBe('—');
  });

  it('always shows two decimals for other currencies', () => {
    setPropertyCurrency('USD');
    expect(formatMoney(10)).toBe('USD\u00a010.00');
    expect(formatMoney('1234.5')).toBe('USD\u00a01,234.50');
  });

  it("a record's own currency wins", () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(5, 'EUR')).toBe('EUR\u00a05.00');
  });

  it('no currency known: the plain number, never a guessed "$"', () => {
    expect(formatMoney(5)).toBe('5.00');
  });

  it('handles negatives, null and garbage', () => {
    setPropertyCurrency('TZS');
    expect(formatMoney(-5000)).toBe('-TZS\u00a05,000');
    expect(formatMoney(0.44)).toBe('TZS\u00a00.44');
    expect(formatMoney(-0.001)).toBe('TZS\u00a00.00');
    expect(formatMoney(null)).toBe('TZS\u00a00');
    expect(formatMoney('abc')).toBe('TZS\u00a00');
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
