import { MD3LightTheme } from 'react-native-paper';
import { DefaultTheme } from '@react-navigation/native';

/**
 * The app's colours: the Easyfix ones of the hotel web app (web/tailwind.config.js) and the
 * POS app. Screens take every colour from here, so the look is changed in this file only.
 * White text is readable (4.5:1) on brand, ok, warn, err, sky and violet.
 */
export const C = {
  white: '#ffffff',
  black: '#000000',
  // Easyfix green, and the lime of the logo
  brand50: '#edfbf9', brand100: '#d4f5f0', brand200: '#adece2',
  brand: '#048374', brandDark: '#02655a', brand800: '#084e46', brand900: '#0b3e39',
  lime: '#a8cf45',
  // Text (ink, muted), then icons and lines, then backgrounds
  ink: '#16191d', muted: '#6b7078', faint: '#9da1a9',
  border: '#d0d4da', line: '#e5e8ec', fill: '#f3f4f7', page: '#fafbfc',
  // Meaning: good, attention, problem, in progress, special
  ok: '#047857', ok100: '#d1fae5',
  warn: '#b45309', warn100: '#fef3c7',
  err: '#dc2626', errDark: '#b91c1c', err100: '#fee2e2',
  sky: '#0369a1', sky100: '#e0f2fe',
  violet: '#6d28d9', violet100: '#ede9fe',
  overlay: 'rgba(0, 0, 0, 0.6)',
};

/** Colours of a status: `fg` for text, borders and dots, `bg` behind the text. */
export const TONES = {
  ok: { fg: C.ok, bg: C.ok100 },
  warn: { fg: C.warn, bg: C.warn100 },
  err: { fg: C.errDark, bg: C.err100 },
  sky: { fg: C.sky, bg: C.sky100 },
  violet: { fg: C.violet, bg: C.violet100 },
  brand: { fg: C.brand800, bg: C.brand100 },
  neutral: { fg: '#3c4047', bg: C.line },
};
export type Tone = keyof typeof TONES;

const CODE_TONES: Record<string, Tone> = {
  // rooms
  VC: 'ok', VD: 'warn', OC: 'sky', OD: 'violet', OOO: 'err', OOS: 'neutral',
  // tasks and requests
  PENDING: 'warn', ASSIGNED: 'violet', IN_PROGRESS: 'sky', ON_HOLD: 'neutral',
  COMPLETED: 'ok', RESOLVED: 'ok', INSPECTED: 'ok', CANCELLED: 'neutral',
  // bookings, invoices, orders
  CONFIRMED: 'sky', CHECKED_IN: 'ok', CHECKED_OUT: 'neutral', NO_SHOW: 'err',
  DRAFT: 'neutral', ISSUED: 'sky', PAID: 'ok', PARTIAL: 'warn', PARTIALLY_PAID: 'warn', OVERDUE: 'err', VOID: 'err', VOIDED: 'err',
  OPEN: 'sky', CLOSED: 'neutral',
  // priorities
  LOW: 'neutral', NORMAL: 'sky', MEDIUM: 'sky', HIGH: 'warn', URGENT: 'err', EMERGENCY: 'err', CRITICAL: 'err',
};
/** Same colour for the same status or priority on every screen. */
export const toneOf = (code?: string | null): Tone => CODE_TONES[code ?? ''] ?? 'neutral';

/** react-native-paper. Every colour is given: the ones left out would be Paper's own purple. */
export const paperTheme = {
  ...MD3LightTheme,
  colors: {
    ...MD3LightTheme.colors,
    primary: C.brand,
    onPrimary: C.white,
    // Only the round action button (FAB) uses this pair
    primaryContainer: C.brand,
    onPrimaryContainer: C.white,
    secondary: C.brandDark,
    onSecondary: C.white,
    secondaryContainer: C.brand100,
    onSecondaryContainer: C.brand800,
    tertiary: C.sky,
    onTertiary: C.white,
    tertiaryContainer: C.sky100,
    onTertiaryContainer: C.sky,
    error: C.err,
    onError: C.white,
    errorContainer: C.err100,
    onErrorContainer: C.errDark,
    background: C.white, // inputs; the page behind the cards is C.page
    onBackground: C.ink,
    surface: C.white,
    onSurface: C.ink,
    surfaceVariant: C.fill,
    onSurfaceVariant: C.muted,
    surfaceDisabled: C.line,
    onSurfaceDisabled: C.faint,
    outline: C.border,
    outlineVariant: C.line,
    inverseSurface: C.ink,
    inverseOnSurface: C.white,
    inversePrimary: C.brand200,
    elevation: {
      level0: 'transparent', level1: C.white, level2: C.white,
      level3: C.white, level4: C.white, level5: C.white,
    },
  },
};

/** Headers and tabs: white, like the top bar of the hotel web app. */
export const navigationTheme = {
  ...DefaultTheme,
  colors: {
    ...DefaultTheme.colors,
    primary: C.brand, background: C.page, card: C.white, text: C.ink, border: C.line, notification: C.err,
  },
};
