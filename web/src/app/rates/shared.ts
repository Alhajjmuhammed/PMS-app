import { parseLocalDate, toLocalDateString } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { dateLocale, t } from '@/lib/i18n';

export interface RoomType { id: number; name: string; base_rate?: string | number; max_occupancy?: number; is_active?: boolean }
export interface Plan { id: number; name: string; code: string; is_active?: boolean; room_rates_count?: number }
export interface Season { id: number; name: string; start_date: string; end_date: string; priority: number; is_active: boolean }
export interface RoomRate {
  id: number; rate_plan: number; room_type: number; season: number | null; is_active: boolean;
  single_rate: string; double_rate: string; extra_adult: string; extra_child: string;
  [weekday: `${string}day_rate`]: string | null;
}
export interface DateRate {
  id: number; room_type: number; room_type_name: string; rate_plan: number | null; rate_plan_name: string | null;
  date: string; rate: string | null; is_closed: boolean;
}

/** Monday first, as the server counts them (0 = Monday). */
export const WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'] as const;
export type Weekday = (typeof WEEKDAYS)[number];
/** "Mon" / "Jtt" (5 January 2026 was a Monday). */
export const weekdayName = (i: number, width: 'short' | 'long' = 'short'): string =>
  new Date(2026, 0, 5 + i).toLocaleDateString(dateLocale('en-GB'), { weekday: width });

export const addDays = (day: string, n: number): string => {
  const date = parseLocalDate(day);
  date.setDate(date.getDate() + n);
  return toLocalDateString(date);
};

/** The season that counts first where several cover a day (same order as PricingService.seasons_by_precedence). */
export const bySeasonRank = (a: Season, b: Season): number =>
  b.priority - a.priority || b.start_date.localeCompare(a.start_date) || a.id - b.id;

/** The seasons (switched on) that share days with this one. */
export const overlaps = (season: Season, all: Season[]): Season[] =>
  !season.is_active ? [] : all.filter((x) => x.id !== season.id && x.is_active && x.start_date <= season.end_date && x.end_date >= season.start_date);

export interface DayGroup { key: string; room_type: number; room_type_name: string; rate_plan: number | null; rate_plan_name: string | null; from: string; to: string; rate: string | null; is_closed: boolean }

/** Days in a row with the same price are one line. */
export function groupDays(days: DateRate[]): DayGroup[] {
  const groups: DayGroup[] = [];
  const sorted = [...days].sort((a, b) =>
    a.room_type_name.localeCompare(b.room_type_name) || a.room_type - b.room_type || (a.rate_plan ?? 0) - (b.rate_plan ?? 0) || a.date.localeCompare(b.date));
  for (const day of sorted) {
    const last = groups[groups.length - 1];
    if (last && last.room_type === day.room_type && last.rate_plan === day.rate_plan && last.is_closed === day.is_closed
      && Number(last.rate ?? -1) === Number(day.rate ?? -1) && addDays(last.to, 1) === day.date) last.to = day.date;
    else groups.push({ ...day, key: String(day.id), from: day.date, to: day.date });
  }
  return groups;
}

export interface CalendarDay {
  date: string; rate: string | null; closed: boolean; source: 'DATE' | 'WEEKDAY' | 'SEASON' | 'PLAN' | 'BASE' | null;
  season: string | null; plan: string | null; rules: { name: string; percent: string }[];
}

/** Which rule gave the price, in words. */
export function ruleText(day: CalendarDay): string {
  switch (day.source) {
    case 'DATE': return t('Price of this day');
    case 'WEEKDAY': return day.season && day.season !== 'Standard' ? t('Weekday price: {season}', { season: day.season }) : t('Weekday price');
    case 'SEASON': return t('Season: {season}', { season: day.season ?? '' });
    case 'PLAN': return t('All-year price');
    case 'BASE': return t('Price of the room type');
    default: return t('No price');
  }
}
export const ruleChange = (rule: { name: string; percent: string }): string =>
  `${rule.name} ${Number(rule.percent) > 0 ? '+' : ''}${Number(rule.percent)}%`;

/** "1 Dec 2026 – 5 Jan 2027", one day alone. */
export const days = (from: string, to: string, show: (d: Date) => string): string =>
  (from === to ? show(parseLocalDate(from)) : `${show(parseLocalDate(from))} – ${show(parseLocalDate(to))}`);

export const money = (amount: string | number | null): string => (amount === null ? '—' : formatMoney(amount));
export const plain = (value: string | number | null | undefined): string => (value === null || value === undefined || value === '' ? '' : String(Number(value)));
