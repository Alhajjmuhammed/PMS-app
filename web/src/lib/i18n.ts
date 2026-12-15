/**
 * Language of the app: English texts are the keys, sw.json holds the Swahili ones.
 *
 *   t('Add room')                     inside a component / function
 *   t('{count} rooms', { count })     placeholders keep their names in the Swahili text
 *   msg('Add room')                   a constant outside functions; show it with t(constant)
 *
 * A text without a Swahili entry stays English. The whole app is drawn again when the
 * language changes (components/LanguageBoundary.tsx), so t() needs no hook.
 * src/lib/__tests__/i18n.test.ts checks every t() / msg() text has an entry.
 */
import sw from './sw.json';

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

export function t(text: string, params?: Params): string {
  return translate(language, text, params);
}

export function msg(text: string): string {
  return text;
}

/** A code of the server as text: IN_PROGRESS -> t('In Progress'). */
export function tCode(code: string | null | undefined): string {
  if (!code) return '—';
  return t(code.toLowerCase().replace(/_/g, ' ').replace(/\b(?:(?:hvac|vip|pos|sms|ota)\b|[a-z])/g, (c) => c.toUpperCase()));
}

/** Locale for dates with month and day names: `english` is the one the page used before. */
export function dateLocale(english = 'en-US'): string {
  return language === 'sw' ? 'sw-TZ' : english;
}
