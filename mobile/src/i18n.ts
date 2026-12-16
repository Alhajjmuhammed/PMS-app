/**
 * Language of the app: English texts are the keys, sw.json holds the Swahili ones
 * (the same small module as web/src/lib/i18n.ts).
 *
 *   t('Add room')                     inside a component / function
 *   t('{count} rooms', { count })     placeholders keep their names in the Swahili text
 *   msg('Add room')                   a constant outside functions; show it with t(constant)
 *
 * A text without a Swahili entry stays English. App.tsx draws everything again when the
 * language changes, so t() needs no hook. src/__tests__/i18n.test.ts checks the entries.
 */
import { useSyncExternalStore } from 'react';
import * as SecureStore from 'expo-secure-store';
import sw from './sw.json';

export type Language = 'en' | 'sw';
export const LANGUAGES: { code: Language; name: string }[] = [
  { code: 'en', name: 'English' },
  { code: 'sw', name: 'Kiswahili' },
];
type Params = Record<string, unknown>;

const swahili: Record<string, string> = sw;
/** Language of the sign-in screen on this phone. */
const DEVICE_KEY = 'pms_language';
let device: Language = 'en';
/** The signed-in user's own choice (kept on the server); it wins over the phone's. */
let own: Language | null = null;
const listeners = new Set<() => void>();

export function isLanguage(value: unknown): value is Language {
  return value === 'en' || value === 'sw';
}

export function getLanguage(): Language {
  return own ?? device;
}

const change = (apply: () => void) => {
  const before = getLanguage();
  apply();
  if (getLanguage() !== before) listeners.forEach((fn) => fn());
};

/** From the profile of /auth/me; signed out or never chosen: the phone's. */
export function setUserLanguage(language: unknown): void {
  change(() => { own = isLanguage(language) ? language : null; });
}

export function setDeviceLanguage(language: Language): void {
  change(() => { device = language; });
  SecureStore.setItemAsync(DEVICE_KEY, language).catch(() => null);   // else for this visit only
}

export async function loadDeviceLanguage(): Promise<void> {
  const saved = await SecureStore.getItemAsync(DEVICE_KEY).catch(() => null);
  if (isLanguage(saved)) change(() => { device = saved; });
}

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
};

export function useLanguage(): Language {
  return useSyncExternalStore(subscribe, getLanguage, getLanguage);
}

export function translate(lang: Language, text: string, params?: Params): string {
  const found = lang === 'sw' && Object.prototype.hasOwnProperty.call(swahili, text) ? swahili[text] : text;
  if (!params) return found;
  return found.replace(/\{(\w+)\}/g, (whole, name) => (name in params ? String(params[name] ?? '') : whole));
}

export function t(text: string, params?: Params): string {
  return translate(getLanguage(), text, params);
}

export function msg(text: string): string {
  return text;
}

/** A code of the server as text: IN_PROGRESS -> t('In Progress'). */
export function tCode(code: string | null | undefined): string {
  if (!code) return '—';
  return t(code.toLowerCase().replace(/_/g, ' ').replace(/\b(?:(?:hvac|vip|pos|sms|ota)\b|[a-z])/g, (c) => c.toUpperCase()));
}

/** Dictionary texts with values in them, as patterns: "Room {room} is occupied." finds "Room 12 is occupied.". */
let patterns: { start: string; find: RegExp; names: string[]; text: string }[] | null = null;

/** Title of a notification; the other texts with so few fixed letters would fit too much. */
const ROOM_WORK = 'Room {number}: {kind}';

function serverPatterns() {
  patterns ??= Object.keys(swahili)
    .filter((key) => /\{\w+\}/.test(key) && (key === ROOM_WORK || key.replace(/\{\w+\}/g, '').replace(/[^A-Za-z]/g, '').length >= 6))
    .sort((a, b) => b.replace(/\{\w+\}/g, '').length - a.replace(/\{\w+\}/g, '').length)
    .map((key) => ({
      start: key.slice(0, key.indexOf('{')),
      find: new RegExp(/^/.source + key.split(/\{\w+\}/)
        .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, (c) => `\\${c}`)).join('([\\s\\S]+?)') + /$/.source),
      names: (key.match(/\{\w+\}/g) ?? []).map((name) => name.slice(1, -1)),
      text: key,
    }));
  return patterns;
}

/** A value inside a server text that is itself words: a status, a payment method, a reason. */
function serverValue(name: string, value: string): string {
  if (name === 'status') return tCode(value.replace(/ /g, '_'));
  if (name === 'month') return value.split(' ').map((word) => t(word)).join(' ');   // "December 2026"
  return ['method', 'reason', 'kind'].includes(name) ? tServer(value) : value;
}

/** "30 Dec 2026" inside a text of the server. */
const SWAHILI_MONTHS: Record<string, string> = { Jan: 'Jan', Feb: 'Feb', Mar: 'Mac', Apr: 'Apr', May: 'Mei', Jun: 'Jun', Jul: 'Jul', Aug: 'Ago', Sep: 'Sep', Oct: 'Okt', Nov: 'Nov', Dec: 'Des' };
const ENGLISH_DATE = /\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4})\b/g;

/**
 * A text written by the server (an error, a bill line, a log entry) in the user's language:
 * the server writes English with the values already filled in. Unknown texts stay as sent.
 */
export function tServer(text: string): string {
  if (getLanguage() !== 'sw' || Object.prototype.hasOwnProperty.call(swahili, text)) return t(text);
  for (const p of serverPatterns()) {
    const found = text.startsWith(p.start) && p.find.exec(text);
    if (found) return t(p.text, Object.fromEntries(p.names.map((name, i) => [name, serverValue(name, found[i + 1])])));
  }
  return text.replace(ENGLISH_DATE, (_, day, month, year) => `${day} ${SWAHILI_MONTHS[month]} ${year}`);
}

/** Locale for dates with month and day names: `english` is the one the screen used before. */
export function dateLocale(english = 'en-US'): string {
  return getLanguage() === 'sw' ? 'sw-TZ' : english;
}
