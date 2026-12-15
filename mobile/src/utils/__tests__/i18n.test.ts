/**
 * Swahili: every text a screen passes to t() / msg() / tNodes() / translate() has an
 * entry with the same placeholders, and the translated screens have no plain English left.
 */
import * as fs from 'fs';
import * as path from 'path';
import * as ts from 'typescript';
import sw from '../../sw.json';
import * as SecureStore from 'expo-secure-store';
import {
  getLanguage, loadDeviceLanguage, setDeviceLanguage, setUserLanguage, t, tCode, dateLocale, tServer,
} from '../../i18n';
import { validators } from '../validation';

/** Names that stay as they are in every language. */
const NAMES = /Hotel PMS( Mobile v[\d.]+)?/g;
const NOT_YET: string[] = ['components/NotificationProvider.tsx', 'screens/notifications/NotificationListScreen.tsx',
  'screens/profile/ProfileScreen.tsx'];

const SRC = path.join(__dirname, '../..');
const swahili: Record<string, string> = sw;
const FUNCTIONS = ['t', 'msg', 'tNodes', 'translate', 'tr'];

function sources(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === '__tests__' ? [] : sources(p);
    return /\.tsx?$/.test(p) ? [p] : [];
  });
}

const files = sources(SRC).map((file) => {
  const text = fs.readFileSync(file, 'utf8');
  const kind = file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  return { name: path.relative(SRC, file), source: ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, kind) };
});
const translated = files.filter((f) => /from '[^']*i18n'/.test(f.source.text));
const lineOf = (f: { name: string; source: ts.SourceFile }, n: ts.Node) =>
  `${f.name}:${f.source.getLineAndCharacterOfPosition(n.getStart()).line + 1}`;

function walk(node: ts.Node, visit: (n: ts.Node) => void) {
  visit(node);
  ts.forEachChild(node, (child) => walk(child, visit));
}

/** The literal texts an argument can be: 'a', x ? 'a' : 'b', name ?? 'a'. */
function literals(node: ts.Node | undefined): ts.StringLiteralLike[] {
  if (!node) return [];
  if (ts.isStringLiteralLike(node)) return [node];
  if (ts.isParenthesizedExpression(node)) return literals(node.expression);
  if (ts.isConditionalExpression(node)) return [...literals(node.whenTrue), ...literals(node.whenFalse)];
  if (ts.isBinaryExpression(node)) return [...literals(node.left), ...literals(node.right)];
  return [];
}

const calls = translated.flatMap((f) => {
  const found: { at: string; fn: string; text: string; node: ts.Node }[] = [];
  walk(f.source, (n) => {
    if (!ts.isCallExpression(n) || !ts.isIdentifier(n.expression) || !FUNCTIONS.includes(n.expression.text)) return;
    const fn = n.expression.text;
    literals(n.arguments[fn === 'translate' ? 1 : 0]).filter((a) => a.text.trim())
      .forEach((a) => found.push({ at: lineOf(f, a), fn, text: a.text, node: n }));
  });
  return found;
});
const placeholders = (text: string) => Array.from(new Set(text.match(/\{\w+\}/g) ?? [])).sort().join(' ');

const LABELS = /^(title|subtitle|label|message|hint|description|aria-label|accessibilityLabel|accessibilityHint|saveLabel|savingLabel)$/;

describe('texts of the translated screens', () => {
  it('finds them', () => {
    expect(translated.length).toBeGreaterThan(25);
    expect(calls.length).toBeGreaterThan(400);
  });

  it('each has a Swahili entry', () => {
    expect(calls.filter((c) => !swahili[c.text]).map((c) => `${c.at} ${c.text}`)).toEqual([]);
  });

  it('entries keep the placeholders', () => {
    expect(Object.entries(swahili).filter(([en, text]) => !text || placeholders(en) !== placeholders(text))).toEqual([]);
  });

  it('a constant outside functions is marked with msg(), never translated once with t()', () => {
    const early = calls.filter((c) => {
      if (c.fn === 'msg') return false;
      for (let p = c.node.parent; p; p = p.parent) if (ts.isFunctionLike(p)) return false;
      return true;
    });
    expect(early.map((c) => c.at)).toEqual([]);
  });

  it('no parameter or variable hides t()', () => {
    const hidden = translated.flatMap((f) => {
      if (!/import \{[^}]*\bt\b[^}]*\} from '[^']*i18n'/.test(f.source.text)) return [];
      const at: string[] = [];
      walk(f.source, (n) => {
        if ((ts.isParameter(n) || ts.isVariableDeclaration(n)) && n.name.getText() === 't') at.push(lineOf(f, n));
      });
      return at;
    });
    expect(hidden).toEqual([]);
  });

  it('no plain text is left between the tags or in a label', () => {
    const left = translated.filter((f) => !NOT_YET.includes(f.name)).flatMap((f) => {
      const at: string[] = [];
      walk(f.source, (n) => {
        const text = ts.isJsxText(n) ? n.text.replace(/&\w+;/g, '')
          : ts.isJsxAttribute(n) && LABELS.test(n.name.getText()) && n.initializer && ts.isStringLiteral(n.initializer)
            ? n.initializer.text : '';
        if (/[A-Za-z]{3}/.test(text.replace(NAMES, ''))) at.push(`${lineOf(f, n)} ${text.trim()}`);
      });
      return at;
    });
    expect(left).toEqual([]);
  });
});

describe('language', () => {
  beforeEach(() => { (SecureStore.setItemAsync as jest.Mock).mockResolvedValue(undefined); });
  afterEach(() => { setUserLanguage(null); setDeviceLanguage('en'); });

  it("a user's own language wins over the phone's; signed out: the phone's again", () => {
    setDeviceLanguage('sw');
    expect(t('Rooms')).toBe('Vyumba');
    setUserLanguage('en');
    expect(t('Rooms')).toBe('Rooms');
    setUserLanguage('');          // never chosen
    expect(getLanguage()).toBe('sw');
    setUserLanguage(undefined);
    expect(getLanguage()).toBe('sw');
  });

  it('the phone remembers the language of the sign-in screen', async () => {
    setDeviceLanguage('en');
    expect(SecureStore.setItemAsync).toHaveBeenLastCalledWith('pms_language', 'en');
    (SecureStore.getItemAsync as jest.Mock).mockResolvedValueOnce('sw');
    await loadDeviceLanguage();
    expect(getLanguage()).toBe('sw');
  });

  it('fills placeholders, falls back to English', () => {
    setUserLanguage('sw');
    expect(t('Room {room_number}', { room_number: '101' })).toBe('Chumba 101');
    expect(t('A text nobody translated')).toBe('A text nobody translated');
    expect(tCode('IN_PROGRESS')).toBe('Inaendelea');
    expect(tCode('HVAC')).toBe('Viyoyozi (HVAC)');
    expect(dateLocale()).toBe('sw-TZ');
    expect(validators.required('', 'First name').error).toBe('Jina la kwanza: inahitajika');
  });

  it('translates what the server wrote, with its values', () => {
    const owes = 'The guest still owes TZS 20,000 (folio F-7). Take the payment before checking out.';
    expect(tServer(owes)).toBe(owes);
    setUserLanguage('sw');
    expect(tServer(owes)).toBe('Mgeni bado anadaiwa TZS 20,000 (folio F-7). Pokea malipo kabla hajatoka.');
    expect(tServer('Cannot confirm a reservation with status CANCELLED')).toBe('Nafasi yenye hali hii haiwezi kuthibitishwa: Imeghairiwa');
    expect(tServer('Cancelled: Discount on room (10%)')).toBe('Imefutwa: Punguzo la chumba (10%)');
    expect(tServer('Extra towels')).toBe('Extra towels');
  });

  it('the two apps use the same words', () => {
    const web = JSON.parse(fs.readFileSync(path.join(SRC, '../../web/src/lib/sw.json'), 'utf8'));
    expect(Object.keys(swahili).filter((k) => web[k] !== undefined && web[k] !== swahili[k])).toEqual([]);
  });
});
