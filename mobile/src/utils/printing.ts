/**
 * Printing and sharing a PDF the server made. The app draws no bill of its own, so a paper
 * from the phone is the same as one from the web. The browser preview uses printing.web.ts.
 */
import { Directory, File, Paths } from 'expo-file-system';
import * as Print from 'expo-print';
import * as Sharing from 'expo-sharing';
import { Platform } from 'react-native';
import { msg } from '../i18n';

export type PrintJob = 'print' | 'share';
type Answer = { data: ArrayBuffer; headers?: any };

/** For people: `message` is an English text of sw.json. */
export class PrintError extends Error {}

/** The name the server gave the file, safe for a phone's file system. */
export function fileName(answer: Answer): string {
  const given = /filename="?([^";]+)/.exec(String(answer.headers?.['content-disposition'] ?? ''))?.[1] ?? '';
  const name = given.replace(/\.pdf$/i, '').replace(/[^\w.-]+/g, '_').replace(/^[._]+/, '').slice(0, 80);
  return `${name || 'document'}.pdf`;
}

/** A proxy or a sign-in page of the Wi-Fi may answer with something else. */
export function checkPdf({ data }: Answer): Uint8Array<ArrayBuffer> {
  const bytes = new Uint8Array(data ?? new ArrayBuffer(0));
  if (String.fromCharCode(...bytes.slice(0, 5)) !== '%PDF-') {
    throw new PrintError(msg('The document did not arrive completely. Try again.'));
  }
  return bytes;
}

/** Bills and payslips are not collected on the phone: the folder holds only the last one. */
function save(answer: Answer): File {
  const bytes = checkPdf(answer);
  try {
    const folder = new Directory(Paths.cache, 'print');
    if (folder.exists) folder.delete();
    folder.create({ intermediates: true, idempotent: true });
    const file = new File(folder, fileName(answer));
    file.create({ overwrite: true });
    file.write(bytes);
    return file;
  } catch {
    throw new PrintError(msg('The document could not be saved on this phone. Check that there is free space.'));
  }
}

export async function deliver(job: PrintJob, answer: Answer): Promise<void> {
  const { uri } = save(answer);
  if (job === 'share') {
    if (!(await Sharing.isAvailableAsync())) {
      throw new PrintError(msg('This phone has no app that can take the PDF.'));
    }
    try {
      await Sharing.shareAsync(uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf' });
    } catch {
      throw new PrintError(msg('This phone has no app that can take the PDF.'));
    }
    return;
  }
  try {
    await Print.printAsync({ uri });
  } catch (error: any) {
    // An iPhone reports a closed print window as an error
    if (Platform.OS === 'ios' && /INCOMPLETE|did not complete/i.test(`${error?.code} ${error?.message}`)) return;
    throw new PrintError(msg('This phone cannot print. Use Share PDF to send it to an app that can, or to another phone.'));
  }
}
