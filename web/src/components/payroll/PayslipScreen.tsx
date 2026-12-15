'use client';

/** A payslip with its language, print and PDF buttons; `base` is the API address of the payslip. */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowLeftIcon, DocumentArrowDownIcon, PrinterIcon } from '@heroicons/react/24/outline';
import PayslipDocument, { PayslipDoc } from '@/components/payroll/PayslipDocument';
import { LoadingState, Toast, btnPrimary, btnSecondary } from '@/components/ui';
import { download, useToast } from '@/components/payroll/parts';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { LANGUAGES, Language, getLanguage, t, translate } from '@/lib/i18n';

export default function PayslipScreen({ base, back }: { base: string; back: (doc: PayslipDoc | null) => string }) {
  const [doc, setDoc] = useState<PayslipDoc | null>(null);
  const [lang, setLang] = useState<Language>(getLanguage);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [toast, show] = useToast();

  useEffect(() => {
    api.get<PayslipDoc>(base).then((r) => setDoc(r.data), (err) => setError(apiErrorMessage(err, t('Failed to load the payslip'))));
  }, [base]);
  // The browser offers the page title as the file name ("Save as PDF").
  useEffect(() => {
    if (!doc) return undefined;
    const before = document.title;
    document.title = `${translate(lang, 'Payslip')} ${translate(lang, doc.month)} ${doc.year} ${doc.employee.name}`;
    return () => { document.title = before; };
  }, [doc, lang]);

  const pdf = async () => {
    if (!doc || busy) return;
    setBusy(true);
    try {
      await download(`${base}pdf/`, { lang }, `${translate(lang, 'Payslip')} ${translate(lang, doc.month)} ${doc.year} ${doc.employee.name}.pdf`, 'application/pdf');
    } catch (err) {
      show(apiErrorMessage(err, t('Download failed')), false);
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
          <Link href={back(doc)} className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" />{' '}{t('Back')}</Link>
          <span className="flex-1" />
          <label className="flex items-center gap-2 text-sm text-slate-600">
            {t('Language')}
            <select value={lang} onChange={(e) => setLang(e.target.value as Language)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm">
              {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
            </select>
          </label>
          <button onClick={pdf} disabled={!doc || busy} className={btnSecondary}>
            <DocumentArrowDownIcon className="h-4 w-4" />{' '}{t('Download PDF')}
          </button>
          <button onClick={() => window.print()} disabled={!doc} className={btnPrimary}>
            <PrinterIcon className="h-4 w-4" />{' '}{t('Print')}
          </button>
        </div>
      </div>
      <div className="py-6 print:py-0">
        {error ? <p className="p-10 text-center text-sm text-red-600">{error}</p> : doc ? <PayslipDocument doc={doc} lang={lang} /> : <LoadingState />}
      </div>
    </div>
  );
}
