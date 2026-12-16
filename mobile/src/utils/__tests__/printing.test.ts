/** The server's PDF to the phone's print window or to another app. */
import { deliver, fileName } from '../printing';
import { formatErrorMessage, readable } from '../../services/api';

const mockPrint = jest.fn();
const mockShare = jest.fn();
const mockAvailable = jest.fn();
const mockWritten: { path: string; bytes: number }[] = [];
let mockFull = false;
let mockFolders = 0;
jest.mock('expo-print', () => ({ printAsync: (o: any) => mockPrint(o) }));
jest.mock('expo-sharing', () => ({ isAvailableAsync: () => mockAvailable(), shareAsync: (uri: string, o: any) => mockShare(uri, o) }));
jest.mock('expo-file-system', () => ({
  Paths: { cache: 'file:///cache' },
  Directory: class {
    uri: string;
    exists = true;
    constructor(...p: string[]) { this.uri = p.join('/'); }
    delete() { mockFolders -= 1; mockWritten.length = 0; }
    create() { mockFolders += 1; }
  },
  File: class {
    uri: string;
    constructor(folder: any, name: string) { this.uri = `${folder.uri}/${name}`; }
    create() { if (mockFull) throw new Error('ENOSPC'); }
    write(bytes: Uint8Array) { mockWritten.push({ path: this.uri, bytes: bytes.length }); }
  },
}));

const bytes = (text: string) => Uint8Array.from(text, (c) => c.charCodeAt(0)).buffer;
const pdf = (name = 'invoice_INV-7.pdf') => ({ data: bytes('%PDF-1.4 x'), headers: { 'content-disposition': `attachment; filename="${name}"` } });

beforeEach(() => {
  jest.clearAllMocks();
  mockWritten.length = 0;
  mockFull = false;
  mockAvailable.mockResolvedValue(true);
  mockShare.mockResolvedValue(undefined);
  mockPrint.mockResolvedValue(undefined);
});

it('prints the file of the server and keeps only the last one', async () => {
  await deliver('print', pdf());
  await deliver('print', pdf('payslip_11.pdf'));
  expect(mockPrint).toHaveBeenLastCalledWith({ uri: 'file:///cache/print/payslip_11.pdf' });
  expect(mockWritten).toEqual([{ path: 'file:///cache/print/payslip_11.pdf', bytes: 10 }]);
  expect(mockShare).not.toHaveBeenCalled();
});

it('shares it as a PDF', async () => {
  await deliver('share', pdf());
  expect(mockShare).toHaveBeenCalledWith('file:///cache/print/invoice_INV-7.pdf', { mimeType: 'application/pdf', UTI: 'com.adobe.pdf' });
  expect(mockPrint).not.toHaveBeenCalled();
});

it('makes a safe file name', () => {
  expect(fileName(pdf('../../a b/ç.pdf'))).toBe('a_b_.pdf');
  expect(fileName({ data: bytes('') })).toBe('document.pdf');
});

it('a closed print window on an iPhone is no error', async () => {
  mockPrint.mockRejectedValue(Object.assign(new Error('Printing did not complete'), { code: 'ERR_PRINT_INCOMPLETE' }));
  await expect(deliver('print', pdf())).resolves.toBeUndefined();
});

it('says what is wrong', async () => {
  mockPrint.mockRejectedValue(new Error('PrintManager not available'));
  await expect(deliver('print', pdf())).rejects.toThrow('This phone cannot print.');
  mockAvailable.mockResolvedValue(false);
  await expect(deliver('share', pdf())).rejects.toThrow('no app that can take the PDF');
  mockFull = true;
  await expect(deliver('print', pdf())).rejects.toThrow('free space');
  await expect(deliver('print', { data: bytes('<html>Sign in to the Wi-Fi') })).rejects.toThrow('did not arrive completely');
});

it('reads the message of a refused PDF', () => {
  const data = readable(bytes(unescape(encodeURIComponent('{"detail":"Huna ruhusa – é"}'))));
  expect(data).toEqual({ detail: 'Huna ruhusa – é' });
  expect(formatErrorMessage({ response: { status: 403, data } })).toBe('Huna ruhusa – é');
  expect(readable(bytes('<html>'))).toBeUndefined();
  expect(readable({ detail: 'x' })).toEqual({ detail: 'x' });
});
