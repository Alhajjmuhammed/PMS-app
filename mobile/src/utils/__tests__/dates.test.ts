import { addLocalDays, parseLocalDate, toLocalDateString } from '../dates';

describe('local business dates', () => {
  it('today is the local day, not the UTC day', () => {
    expect(toLocalDateString(new Date(2026, 0, 1, 0, 30))).toBe('2026-01-01');
    expect(toLocalDateString(new Date(2026, 11, 31, 23, 30))).toBe('2026-12-31');
  });

  it('adds calendar days', () => {
    expect(addLocalDays(-29, new Date(2026, 2, 1, 0, 30))).toBe('2026-01-31');
    expect(addLocalDays(1, new Date(2026, 11, 31, 23, 30))).toBe('2027-01-01');
  });

  it('parses date-only strings as local midnight', () => {
    const d = parseLocalDate('2026-03-15');
    expect([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours()]).toEqual([2026, 2, 15, 0]);
  });
});
