'use client';

/** The guest's bill / invoice of a folio, ready to print. Printing hides the buttons. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { ArrowLeftIcon, DocumentArrowDownIcon, DocumentTextIcon, PrinterIcon } from '@heroicons/react/24/outline';
import InvoiceDocument, { BillDocument } from '@/components/InvoiceDocument';
import { LoadingState, Toast, btnPrimary, btnSecondary } from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';

export default function InvoicePage() {
  const { id } = useParams<{ id: string }>();
  const { can } = usePermissions();
  const [doc, setDoc] = useState<BillDocument | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const fail = (err: unknown, text: string) => {
    setToast({ msg: apiErrorMessage(err, text), ok: false });
    setTimeout(() => setToast(null), 4000);
  };

  const load = useCallback(async () => {
    try {
      setDoc((await api.get<BillDocument>(`/api/v1/billing/folios/${id}/document/`)).data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to load the bill'));
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);

  // The browser offers the page title as the file name ("Save as PDF").
  useEffect(() => {
    if (!doc) return undefined;
    const before = document.title;
    document.title = `${doc.title} ${doc.number || doc.folio_number}`;
    return () => { document.title = before; };
  }, [doc]);

  const createInvoice = async () => {
    if (!doc) return;
    setBusy(true);
    try {
      await api.post('/api/v1/billing/invoices/', { folio: doc.folio_id, bill_to_name: doc.bill_to.name });
      await load();
    } catch (err) {
      fail(err, 'Failed to create the invoice');
    } finally {
      setBusy(false);
    }
  };

  const downloadPdf = async () => {
    if (!doc) return;
    setBusy(true);
    try {
      const resp = await api.get(`/api/v1/billing/folios/${id}/export/`, { responseType: 'blob' });
      const url = URL.createObjectURL(new Blob([resp.data], { type: 'application/pdf' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `${doc.number || doc.folio_number}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      fail(err, 'Download failed');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 print:bg-white">
      <style>{'@page { size: A4; margin: 14mm; }'}</style>
      <Toast toast={toast} />
      <div className="sticky top-0 z-10 border-b border-slate-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-[210mm] flex-wrap items-center gap-2 px-4 py-3">
          <Link href={`/billing/${id}`} className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" /> Back to folio</Link>
          <span className="flex-1" />
          {doc && !doc.invoice_id && can('billing.edit') && (
            <button onClick={createInvoice} disabled={busy} className={btnSecondary}>
              <DocumentTextIcon className="h-4 w-4" /> Create invoice
            </button>
          )}
          <button onClick={downloadPdf} disabled={!doc || busy} className={btnSecondary}>
            <DocumentArrowDownIcon className="h-4 w-4" /> Download PDF
          </button>
          <button onClick={() => window.print()} disabled={!doc} className={btnPrimary}>
            <PrinterIcon className="h-4 w-4" /> Print
          </button>
        </div>
      </div>
      <div className="py-6 print:py-0">
        {error ? <p className="p-10 text-center text-sm text-red-600">{error}</p>
          : doc ? <InvoiceDocument doc={doc} /> : <LoadingState />}
      </div>
    </div>
  );
}
