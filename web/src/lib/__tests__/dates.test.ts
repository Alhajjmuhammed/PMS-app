import { setLanguage } from '../i18n';
import { hotelTime, monthLabel, parseLocalDate, showDate, setPropertyTimeZone, timeZoneChoices, stayOverlaps, toLocalDateString } from '../dates';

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

describe('the hotel\'s clock', () => {
  afterEach(() => { setPropertyTimeZone(null); jest.useRealTimers(); });

  it.each([
    ['2026-12-15T20:59:59Z', '2026-12-15', 23],
    ['2026-12-15T21:00:00Z', '2026-12-16', 0],
    ['2026-12-31T21:30:00Z', '2027-01-01', 0],
  ])('%s in Dar es Salaam is %s', (moment, day, hour) => {
    setPropertyTimeZone('Africa/Dar_es_Salaam');
    jest.useFakeTimers().setSystemTime(new Date(moment));
    expect(toLocalDateString()).toBe(day);
    expect(hotelTime().getHours()).toBe(hour);
    expect(toLocalDateString(parseLocalDate(moment))).toBe(day);
  });

  it('a calendar date stays the same day in any zone', () => {
    setPropertyTimeZone('Pacific/Auckland');
    expect(toLocalDateString(parseLocalDate('2026-12-15'))).toBe('2026-12-15');
  });

  it('without a zone, or with an unknown one, it is the device\'s clock', () => {
    const moment = new Date('2026-12-15T10:00:00Z');
    expect(hotelTime(moment).getTime()).toBe(moment.getTime());
    setPropertyTimeZone('Nowhere/Town');
    expect(hotelTime(moment).getTime()).toBe(moment.getTime());
    expect(Number.isNaN(hotelTime('rubbish').getTime())).toBe(true);
  });
});

it('time zone choices keep the present one and start with Tanzania', () => {
  expect(timeZoneChoices('Africa/Dar_es_Salaam')[0]).toBe('Africa/Dar_es_Salaam');
  expect(timeZoneChoices('Mars/Base')[0]).toBe('Mars/Base');
  const all = timeZoneChoices('UTC');
  expect(new Set(all).size).toBe(all.length);
});

describe('dates on the screen', () => {
  afterEach(() => setLanguage('en'));

  it('name the month, in the language of the user', () => {
    expect(showDate(parseLocalDate('2026-12-15'))).toBe('15 Dec 2026');
    expect(showDate(new Date('nothing'))).toBe('—');
    setLanguage('sw');
    expect(showDate(parseLocalDate('2026-12-15'))).toBe('15 Des 2026');
    expect(monthLabel(parseLocalDate('2026-12-15'))).toBe('Desemba 2026');
  });
});
