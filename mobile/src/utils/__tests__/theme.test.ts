/** One palette (src/theme.ts): its text is readable, and no screen brings its own colours. */
import fs from 'fs';
import path from 'path';
import { C, TONES } from '../../theme';
import { splitTabs } from '../../navigation/tabs';
import type { TabName } from '../permissions';

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};

describe('theme', () => {
  it.each(Object.entries(TONES))('status colour %s is readable', (_name, { fg, bg }) => {
    expect(contrast(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(['brand', 'brandDark', 'brand900', 'ok', 'warn', 'err', 'errDark', 'sky', 'violet'] as const)(
    'white text on %s is readable', (name) => {
      expect(contrast(C.white, C[name])).toBeGreaterThanOrEqual(4.5);
    });

  it.each(['white', 'page'] as const)('text on %s is readable', (bg) => {
    [C.ink, C.muted, C.brand, C.err].forEach((fg) => expect(contrast(fg, C[bg])).toBeGreaterThanOrEqual(4.5));
  });

  // Still with their old colours, to be changed after the open branches are joined
  const LATER = /^(screens\/(reservations|frontdesk|billing|pos|reports)\/|screens\/POSScreen|services\/notifications)/;
  it('no screen has colours of its own', () => {
    const src = path.join(__dirname, '../..');
    const found = (fs.readdirSync(src, { recursive: true }) as string[])
      .filter((f) => /\.tsx?$/.test(f) && f !== 'theme.ts' && !f.includes('__tests__') && !LATER.test(f))
      .flatMap((f) => (fs.readFileSync(path.join(src, f), 'utf8').match(/['"]#[0-9a-fA-F]{3,8}['"]|rgba?\(/g) ?? []).map((m) => `${f} ${m}`));
    expect(found).toEqual([]);
  });
});

describe('tab bar', () => {
  const tabs = Array.from({ length: 13 }, (_, i) => `T${i}`) as unknown as TabName[];

  it('puts what does not fit under "More"', () => {
    const { shown, more } = splitTabs(tabs, 360);
    expect(shown).toHaveLength(4);
    expect([...shown, ...more]).toEqual(tabs);
  });

  it('shows all when there is room', () => {
    expect(splitTabs(tabs.slice(0, 5), 360).more).toEqual([]);
    expect(splitTabs(tabs, 1024).more).toEqual([]);
  });
});
