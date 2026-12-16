/**
 * CSV files that Excel opens as they are: UTF-8 with a byte order mark, quotes doubled,
 * and no text that a spreadsheet would run as a formula.
 */

/** Plain numbers, "-50000.00" and "+255712345678" included: not a formula. */
const NUMBER = /^[+-]?\d+(\.\d+)?$/;

function cell(value: unknown): string {
  let text = value === null || value === undefined ? '' : String(value);
  // =, +, -, @ (and a leading tab / return) start a formula: an apostrophe makes it text.
  if (/^[=+\-@\t\r]/.test(text) && !NUMBER.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function toCsv(header: string[], rows: unknown[][]): string {
  return [header, ...rows].map((row) => row.map(cell).join(',')).join('\r\n');
}

export function downloadCsv(filename: string, header: string[], rows: unknown[][]): void {
  const blob = new Blob(['﻿', toCsv(header, rows)], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
