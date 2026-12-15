/**
 * Guard: no screen may show money with a fixed "$" / "USD". Amounts go through
 * utils/format.ts (money / moneyOrDash), which uses the property's currency.
 * Reads the source as a syntax tree, so a placeholder inside a template is fine and
 * a "$" in JSX text or right before a placeholder is not.
 */
import * as fs from 'fs';
import * as path from 'path';
import * as ts from 'typescript';

const SRC = path.resolve(__dirname, '../..');

function sourceFiles(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === '__tests__' ? [] : sourceFiles(full);
    return /\.tsx?$/.test(e.name) ? [full] : [];
  });
}

function fixedCurrency(fileName: string, text: string): string[] {
  const sf = ts.createSourceFile(fileName, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const hits: string[] = [];
  const visit = (node: ts.Node) => {
    let shown: string | null = null;
    if (ts.isJsxText(node) || ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)
      || ts.isTemplateHead(node) || ts.isTemplateMiddle(node) || ts.isTemplateTail(node)) shown = node.text;
    const intl = ts.isIdentifier(node) && node.text === 'NumberFormat';
    if (intl || (shown && (shown.includes('$') || /\bUSD\b/.test(shown)))) {
      const { line } = sf.getLineAndCharacterOfPosition(node.getEnd());
      hits.push(`${fileName}:${line + 1}: ${(shown ?? node.getText()).trim().slice(0, 60)}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return hits;
}

describe('no fixed currency in the app', () => {
  it('finds a fixed "$" and leaves template placeholders alone', () => {
    expect(fixedCurrency('a.tsx', 'const a = <b>${x}</b>;')).toHaveLength(1);
    expect(fixedCurrency('a.tsx', 'const a = `$${x}`;')).toHaveLength(1);
    expect(fixedCurrency('a.tsx', 'const a = `${x} rooms`; const b = <b>{x}</b>;')).toEqual([]);
  });

  it('no screen or component has one', () => {
    const hits = sourceFiles(SRC).flatMap((f) => fixedCurrency(path.relative(SRC, f), fs.readFileSync(f, 'utf8')));
    expect(hits).toEqual([]);
  });
});
