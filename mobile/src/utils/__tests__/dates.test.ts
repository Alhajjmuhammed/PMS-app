import { setUserLanguage } from '../../i18n';
import { addLocalDays, displayDate, hotelTime, parseLocalDate, setPropertyTimeZone, toLocalDateString } from '../dates';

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

describe('dates on the screen', () => {
  afterEach(() => { setUserLanguage(null); setPropertyTimeZone(null); });

  it('names the month, in the language of the user, on the clock of the hotel', () => {
    setPropertyTimeZone('Africa/Dar_es_Salaam');
    expect(displayDate('2026-12-15')).toBe('15 Dec 2026');
    expect(displayDate('2026-12-15T22:30:00Z', true)).toBe('16 Dec 2026, 01:30');
    setUserLanguage('sw');
    expect(displayDate('2026-12-15')).toBe('15 Des 2026');
    expect(displayDate(null)).toBe('-');
  });
});
