/**
 * Language of the app: English texts are the keys, sw.json holds the Swahili ones.
 *
 *   t('Add room')                     inside a component / function
 *   t('{count} rooms', { count })     placeholders keep their names in the Swahili text
 *   msg('Add room')                   a constant outside functions; show it with t(constant)
 *
 * A text without a Swahili entry stays English. The whole app is drawn again when the
 * language changes (components/LanguageBoundary.tsx), so t() needs no hook.
 * src/lib/__tests__/i18n.test.tsx checks every t() / msg() text has an entry.
 *
 * Names follow the hotel's place: the keys are those of the Tanzanian mainland (TRA, NSSF),
 * places.json has the texts of Zanzibar (ZRA, ZSSF) and of other countries.
 */
import sw from './sw.json';
import places from './places.json';

export type Language = 'en' | 'sw';
export const LANGUAGES: { code: Language; name: string }[] = [
  { code: 'en', name: 'English' },
  { code: 'sw', name: 'Kiswahili' },
];
type Params = Record<string, unknown>;

const swahili: Record<string, string> = sw;
/** Language of the sign-in page on this device (a signed-in user's own choice wins). */
const DEVICE_KEY = 'pms_language';
let language: Language = 'en';
const listeners = new Set<() => void>();

export function isLanguage(value: unknown): value is Language {
  return value === 'en' || value === 'sw';
}

export function getLanguage(): Language {
  return language;
}

export function setLanguage(next: Language): void {
  if (next === language) return;
  language = next;
  if (typeof document !== 'undefined') document.documentElement.lang = next;
  listeners.forEach((fn) => fn());
}

export function onLanguageChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

export function deviceLanguage(): Language {
  try {
    const saved = window.localStorage.getItem(DEVICE_KEY);
    return isLanguage(saved) ? saved : 'en';
  } catch {
    return 'en';
  }
}

export function setDeviceLanguage(next: Language): void {
  try { window.localStorage.setItem(DEVICE_KEY, next); } catch { /* private mode: this visit only */ }
  setLanguage(next);
}

/** The text in a given language (the invoice is printed in the guest's, not the user's). */
export function translate(lang: Language, text: string, params?: Params): string {
  const found = lang === 'sw' && Object.prototype.hasOwnProperty.call(swahili, text) ? swahili[text] : text;
  if (!params) return found;
  return found.replace(/\{(\w+)\}/g, (whole, name) => (name in params ? String(params[name] ?? '') : whole));
}

/** Where a hotel is; '' = not chosen yet: called as on the mainland. */
export type Place = '' | 'MAINLAND' | 'ZANZIBAR' | 'OTHER';
const words: Record<string, Record<string, string>> = places;
let place: Place = '';

export function getPlace(): Place {
  return place;
}

/** The place of the hotel worked on (AuthContext); the screen is drawn again when its words change. */
export function setPlace(next: Place | null | undefined): void {
  const now = next === 'ZANZIBAR' || next === 'OTHER' ? next : '';
  if (now === place) return;
  place = now;
  listeners.forEach((fn) => fn());
}

/** Several hotels at once: the words of their place, or words that fit everywhere. */
export function placeOf(locations: (string | null | undefined)[]): Place {
  const all = Array.from(new Set(locations.map((x) => x || 'MAINLAND')));
  return all.length > 1 ? 'OTHER' : (all[0] as Place) ?? '';
}

const inPlace = (where: string | null | undefined, text: string): string =>
  (where && words[where] && Object.prototype.hasOwnProperty.call(words[where], text) ? words[where][text] : text);

export function t(text: string, params?: Params): string {
  return translate(language, inPlace(place, text), params);
}

/** t() with the words of a given place: a pay run or a form of another hotel. */
export function tIn(where: string | null | undefined, text: string, params?: Params): string {
  return translate(language, inPlace(where, text), params);
}

export function msg(text: string): string {
  return text;
}

let lowerCase: Record<string, string> | undefined;

/** The name of a field in an error of the server, in small letters: room_type -> "aina ya chumba". */
export function tField(field: string): string {
  const name = field.replace(/_/g, ' ');
  const text = t(name);
  if (language !== 'sw' || text !== name) return text;
  // the label on the form has a capital letter: "Location"
  lowerCase ??= Object.fromEntries(Object.entries(swahili).filter(([key]) => /^[A-Za-z ]+$/.test(key)).map(([key, value]) => [key.toLowerCase(), value]));
  const label = lowerCase[name];
  return label ? (/^[A-Z][a-z]/.test(label) ? label[0].toLowerCase() + label.slice(1) : label) : name;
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
  if (language !== 'sw' || Object.prototype.hasOwnProperty.call(swahili, text)) return t(text);
  for (const p of serverPatterns()) {
    const found = text.startsWith(p.start) && p.find.exec(text);
    if (found) return t(p.text, Object.fromEntries(p.names.map((name, i) => [name, serverValue(name, found[i + 1])])));
  }
  return text.replace(ENGLISH_DATE, (_, day, month, year) => `${day} ${SWAHILI_MONTHS[month]} ${year}`);
}

/** Locale for dates with month and day names: `english` is the one the page used before. */
export function dateLocale(english = 'en-US'): string {
  return language === 'sw' ? 'sw-TZ' : english;
}
