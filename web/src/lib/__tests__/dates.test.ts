import { parseLocalDate, stayOverlaps, toLocalDateString } from '../dates';

describe('parseLocalDate', () => {
  it('parses YYYY-MM-DD as local midnight (new Date() would use UTC midnight)', () => {
    const d = parseLocalDate('2026-03-15');
    expect(d.getFullYear()).toBe(2026);
    expect(d.getMonth()).toBe(2);
    expect(d.getDate()).toBe(15);
    expect(d.getHours()).toBe(0);
    expect(d.getMinutes()).toBe(0);
  });

  it('falls back to Date parsing for datetimes', () => {
    expect(parseLocalDate('2026-03-15T10:00:00Z').toISOString()).toBe('2026-03-15T10:00:00.000Z');
  });
});

describe('toLocalDateString', () => {
  it('uses the local calendar day, not the UTC day', () => {
    // 00:30 local on Jan 1st: toISOString() would give Dec 31st in UTC+ zones
    expect(toLocalDateString(new Date(2026, 0, 1, 0, 30))).toBe('2026-01-01');
    // 23:30 local: toISOString() would give the next day in UTC- zones
    expect(toLocalDateString(new Date(2026, 11, 31, 23, 30))).toBe('2026-12-31');
  });
});

describe('stayOverlaps', () => {
  it('includes stays that span the month boundary', () => {
    expect(stayOverlaps('2026-01-28', '2026-02-03', '2026-02-01', '2026-02-28')).toBe(true);
    expect(stayOverlaps('2026-02-27', '2026-03-02', '2026-02-01', '2026-02-28')).toBe(true);
  });

  it('excludes stays outside the month', () => {
    expect(stayOverlaps('2026-01-10', '2026-01-12', '2026-02-01', '2026-02-28')).toBe(false);
    expect(stayOverlaps('2026-03-01', '2026-03-05', '2026-02-01', '2026-02-28')).toBe(false);
  });

  it('per-day check: arrival and departure days are both shown', () => {
    expect(stayOverlaps('2026-02-10', '2026-02-12', '2026-02-10', '2026-02-10')).toBe(true);
    expect(stayOverlaps('2026-02-10', '2026-02-12', '2026-02-12', '2026-02-12')).toBe(true);
    expect(stayOverlaps('2026-02-10', '2026-02-12', '2026-02-13', '2026-02-13')).toBe(false);
  });
});
