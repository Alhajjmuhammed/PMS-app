/**
 * Swahili: every text a screen passes to t() / msg() / tNodes() / translate() has an
 * entry with the same placeholders, and the translated screens have no plain English left.
 */
import { apiErrorMessage } from '../apiErrors';
import * as fs from 'fs';
import * as path from 'path';
import * as ts from 'typescript';
import sw from '../sw.json';
import { act, render, screen } from '@testing-library/react';
import LanguageBoundary, { LanguageSwitch } from '@/components/LanguageBoundary';
import {
  dateLocale, deviceLanguage, getLanguage, setLanguage, t, tCode, translate, tField, tServer,
} from '../i18n';
import { tNodes } from '../i18nNodes';

/** Names that stay as they are in every language. */
const NAMES = /Easyfix|PMS|MM|DD|YYYY|ISO|EU|Language \/ Lugha/g;
const NOT_YET: string[] = [];

const SRC = path.join(__dirname, '../..');
const swahili: Record<string, string> = sw;
const FUNCTIONS = ['t', 'msg', 'tNodes', 'translate', 'tr', 'tIn'];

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
    literals(n.arguments[fn === 'translate' || fn === 'tIn' ? 1 : 0]).filter((a) => a.text.trim())
      .forEach((a) => found.push({ at: lineOf(f, a), fn, text: a.text, node: n }));
  });
  return found;
});
const placeholders = (text: string) => Array.from(new Set(text.match(/\{\w+\}/g) ?? [])).sort().join(' ');

const LABELS = /^(title|subtitle|label|message|hint|description|aria-label|accessibilityLabel|accessibilityHint|saveLabel|savingLabel)$/;

describe('texts of the translated screens', () => {
  it('finds them', () => {
    expect(translated.length).toBeGreaterThan(35);
    expect(calls.length).toBeGreaterThan(1000);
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
  afterEach(() => { act(() => setLanguage('en')); window.localStorage.clear(); });

  it('names the field and says the fault in Swahili', () => {
    const refused = (data: any) => apiErrorMessage({ response: { status: 400, data } });
    expect(refused({ location: ['Ensure this field has no more than 200 characters.'] })).toBe('location: Ensure this field has no more than 200 characters.');
    setLanguage('sw');
    expect(refused({ location: ['Ensure this field has no more than 200 characters.'] })).toBe('mahali: Herufi zisizidi 200.');
    expect(refused({ amount: ['Ensure that there are no more than 12 digits before the decimal point.'] })).toBe('kiasi: Tarakimu kabla ya nukta zisizidi 12.');
    expect(refused({ status: ['"GONE" is not a valid choice.'] })).toMatch(/: "GONE" si chaguo sahihi\.$/);
    expect(tField('unknown_field')).toBe('unknown field');
  });

  it('fills placeholders and falls back to English', () => {
    expect(t('{count} rooms', { count: 3 })).toBe('3 rooms');
    setLanguage('sw');
    expect(t('{count} rooms', { count: 3 })).toBe('Vyumba 3');
    expect(t('A text nobody translated {x}', { x: 1 })).toBe('A text nobody translated 1');
    expect(t('constructor')).toBe('constructor');
    expect(tCode('IN_PROGRESS')).toBe('Inaendelea');
    expect(tCode(null)).toBe('—');
    expect(dateLocale()).toBe('sw-TZ');
    expect(translate('en', 'Rooms')).toBe('Rooms');
  });

  it('translates what the server wrote, with its values', () => {
    const owes = 'The guest still owes TZS 20,000 (folio F-7). Take the payment before checking out.';
    expect(tServer(owes)).toBe(owes);
    setLanguage('sw');
    expect(tServer(owes)).toBe('Mgeni bado anadaiwa TZS 20,000 (folio F-7). Pokea malipo kabla hajatoka.');
    expect(tServer('Room rate for 2026-12-15 - Room 101')).toBe('Bei ya chumba kwa 2026-12-15 - Chumba 101');
    expect(tServer('Cannot confirm a reservation with status CANCELLED')).toBe('Nafasi yenye hali hii haiwezi kuthibitishwa: Imeghairiwa');
    expect(tServer('Cancelled: Discount on room (10%)')).toBe('Imefutwa: Punguzo la chumba (10%)');
    expect(tServer('Extra towels')).toBe('Extra towels');
  });

  it('puts an element where the Swahili sentence wants it', () => {
    setLanguage('sw');
    const { container } = render(<p>{tNodes('Delete {name}? This cannot be undone.', { name: <b>101</b> })}</p>);
    expect(container.innerHTML).toBe('<p>Ufute <b>101</b>? Hatua hii haiwezi kurudishwa.</p>');
  });

  it('the switch redraws the screen and is remembered on this device', () => {
    const Page = () => <h1>{t('Rooms')}</h1>;
    render(<LanguageBoundary><LanguageSwitch /><Page /></LanguageBoundary>);
    expect(screen.getByRole('heading')).toHaveTextContent('Rooms');
    act(() => screen.getByText('Kiswahili').click());
    expect(screen.getByRole('heading')).toHaveTextContent('Vyumba');
    expect([getLanguage(), deviceLanguage(), document.documentElement.lang]).toEqual(['sw', 'sw', 'sw']);
  });

  it('starts with the language of this device', () => {
    window.localStorage.setItem('pms_language', 'sw');
    render(<LanguageBoundary><h1>x</h1></LanguageBoundary>);
    expect(getLanguage()).toBe('sw');
  });
});
