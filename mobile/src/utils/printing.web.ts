/** printing.ts for the app in a browser (the preview): the browser's own print window, and a download for sharing. */
import { msg } from '../i18n';

export type PrintJob = 'print' | 'share';
type Answer = { data: ArrayBuffer; headers?: any };

export class PrintError extends Error {}

const page = (globalThis as any).document;

function download(url: string, name: string) {
  const link = page.createElement('a');
  link.href = url;
  link.download = name;
  page.body.appendChild(link);
  link.click();
  link.remove();
}

export async function deliver(job: PrintJob, answer: Answer): Promise<void> {
  const { Blob, URL, navigator } = globalThis as any;
  if (String.fromCharCode(...new Uint8Array(answer.data ?? new ArrayBuffer(0)).slice(0, 5)) !== '%PDF-') {
    throw new PrintError(msg('The document did not arrive completely. Try again.'));
  }
  const name = /filename="?([^";]+)/.exec(String(answer.headers?.['content-disposition'] ?? ''))?.[1] ?? 'document.pdf';
  const url = URL.createObjectURL(new Blob([answer.data], { type: 'application/pdf' }));
  setTimeout(() => URL.revokeObjectURL(url), 10 * 60 * 1000);
  // A phone's browser shows no PDF inside a page: there it is a download too
  if (job === 'share' || navigator.pdfViewerEnabled === false) return download(url, name);
  page.getElementById('pdf-to-print')?.remove();
  const frame = page.createElement('iframe');
  frame.id = 'pdf-to-print';
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:1px;height:1px;border:0;opacity:0';
  frame.src = url;
  await new Promise<void>((done) => { frame.onload = () => done(); page.body.appendChild(frame); });
  try {
    frame.contentWindow.focus();
    frame.contentWindow.print();
  } catch {
    download(url, name);
  }
}
