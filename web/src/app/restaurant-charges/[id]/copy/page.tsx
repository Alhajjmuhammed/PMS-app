'use client';

/** A copy of the restaurant order that was charged to a room, for A4 paper or an 80 mm receipt printer. */
import { useEffect, useRef, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import clsx from 'clsx';
import { ArrowLeftIcon, PrinterIcon } from '@heroicons/react/24/outline';
import { LoadingState, Toast, btnPrimary, btnSecondary } from '@/components/ui';
import { OrderDetails } from '@/components/billing/RestaurantOrder';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { LANGUAGES, Language, getLanguage, t, translate } from '@/lib/i18n';
import { RestaurantOrder, restaurantOrder } from '@/lib/restaurantOrder';

type Paper = 'a4' | '80mm';
/** The paper last chosen on this computer. */
const PAPER_KEY = 'pms_copy_paper';
const MM = 96 / 25.4;

export default function OrderCopyPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [order, setOrder] = useState<RestaurantOrder | null>(null);
  const [error, setError] = useState('');
  const [lang, setLang] = useState<Language>(getLanguage);
  const [paper, setPaper] = useState<Paper>('a4');
  const [length, setLength] = useState(200);      // mm of receipt paper
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const sheet = useRef<HTMLElement>(null);
  const tr = (text: string, params?: Record<string, unknown>) => translate(lang, text, params);

  useEffect(() => {
    try { if (window.localStorage.getItem(PAPER_KEY) === '80mm') setPaper('80mm'); } catch { /* private mode */ }
    restaurantOrder.get(id).then(setOrder, (err) => setError(apiErrorMessage(err, t('The order could not be loaded.'))));
  }, [id]);

  // The browser offers the page title as the file name ("Save as PDF").
  useEffect(() => {
    if (!order) return undefined;
    const before = document.title;
    document.title = `${translate(lang, 'COPY')} ${order.order_number}`;
    return () => { document.title = before; };
  }, [order, lang]);

  // A receipt is one page, as long as what is on it
  useEffect(() => {
    const on = sheet.current;
    if (!on) return undefined;
    const measure = () => setLength(Math.max(80, Math.ceil(on.offsetHeight / MM) + 20));
    measure();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(measure);      // another language, another paper, the font arrives late
    observer.observe(on);
    return () => observer.disconnect();
  }, [order, lang, paper]);

  const choose = (next: Paper) => {
    setPaper(next);
    try { window.localStorage.setItem(PAPER_KEY, next); } catch { /* private mode: this time only */ }
  };

  const print = async () => {
    setBusy(true);
    try {
      await restaurantOrder.printed(id);      // in the audit log first, then on paper
      window.print();
    } catch (err) {
      setToast({ msg: apiErrorMessage(err, t('The copy could not be printed. Try again.')), ok: false });
      setTimeout(() => setToast(null), 4000);
    } finally {
      setBusy(false);
    }
  };

  const back = () => {
    if (window.history.length > 1) router.back();
    else router.push(order?.folio_id ? `/billing/${order.folio_id}` : '/restaurant-charges');
  };

  const narrow = paper === '80mm';
  const picker = 'rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm';
  return (
    <div className="min-h-screen bg-slate-100 print:min-h-0 print:bg-white">
      <style>{narrow ? `@page { size: 80mm ${length}mm; margin: 4mm; }` : '@page { size: A4; margin: 14mm; }'}</style>
      <Toast toast={toast} />
      <div className="sticky top-0 z-10 border-b border-slate-200 bg-white print:hidden">
        <div className="mx-auto flex max-w-[210mm] flex-wrap items-center gap-2 px-4 py-3">
          <button type="button" onClick={back} className={btnSecondary}><ArrowLeftIcon className="h-4 w-4" />{' '}{t('Back')}</button>
          <span className="flex-1" />
          <label className="flex items-center gap-2 text-sm text-slate-600">{t('Paper')}
            <select value={paper} onChange={(e) => choose(e.target.value as Paper)} className={picker}>
              <option value="a4">A4</option><option value="80mm">{t('Receipt, 80 mm')}</option>
            </select></label>
          <label className="flex items-center gap-2 text-sm text-slate-600">{t('Language')}
            <select value={lang} onChange={(e) => setLang(e.target.value as Language)} className={picker}>
              {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
            </select></label>
          <button type="button" onClick={print} disabled={!order || busy} className={btnPrimary}><PrinterIcon className="h-4 w-4" />{' '}{t('Print')}</button>
        </div>
      </div>
      <div className="px-2 py-6 print:p-0">
        {error ? <p role="alert" className="p-10 text-center text-sm text-red-600">{error}</p> : !order ? <LoadingState /> : (
          <article ref={sheet} lang={lang} className={clsx('mx-auto space-y-3 bg-white text-slate-800 print:p-0',
            narrow ? 'w-[72mm] p-0 text-[12px] leading-4' : 'max-w-[210mm] p-4 sm:p-8 print:max-w-none')}>
            <header className="space-y-1 text-center">
              <p className="font-semibold">{order.hotel}</p>
              <p className={clsx('inline-block border-2 border-slate-900 px-4 py-1 font-bold tracking-[0.3em]', narrow ? 'text-base' : 'text-xl')}>{tr('COPY')}</p>
              <h1 className={clsx('font-bold', !narrow && 'text-lg')}>{tr('Copy of a restaurant bill charged to room {number}', { number: order.room })}</h1>
              <p className="font-semibold">{tr(order.not_fiscal ?? 'This is not a fiscal receipt.')}</p>
            </header>
            <OrderDetails order={order} lang={lang} narrow={narrow} />
            <footer className="text-center text-xs text-slate-600 print:text-black">
              {tr('Printed by the hotel reception on {date}.', { date: showDate(hotelTime(), true) })}{' '}{tr(order.not_fiscal ?? 'This is not a fiscal receipt.')}
            </footer>
          </article>
        )}
      </div>
    </div>
  );
}
