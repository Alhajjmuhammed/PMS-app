'use client';

/** The emails a guest got about a booking, with "send again" (reservation panel). */
import { useCallback, useEffect, useRef, useState } from 'react';
import { hotelTime, showDate } from '@/lib/dates';
import { apiErrorMessage } from '@/lib/apiErrors';
import { emailStatusClass, guestEmailService, ReservationEmails } from '@/lib/guestEmails';
import { t, tServer } from '@/lib/i18n';

const WORKING = ['PENDING', 'SENDING'];

export default function GuestEmails({ reservationId, status, canSend }: {
  reservationId: number;
  /** Status of the booking: after a change the list is read again. */
  status: string;
  canSend: boolean;
}) {
  const [data, setData] = useState<ReservationEmails | null>(null);
  const [problem, setProblem] = useState('');
  const [note, setNote] = useState('');
  const [sending, setSending] = useState(false);
  const current = useRef(0);

  const load = useCallback(async () => {
    const mine = ++current.current;
    try {
      const answer = await guestEmailService.forReservation(reservationId);
      if (mine === current.current) { setData(answer); setProblem(''); }
    } catch (err) {
      if (mine === current.current) setProblem(apiErrorMessage(err, t('The emails cannot be loaded.')));
    }
  }, [reservationId]);

  useEffect(() => {
    setData(null);
    setNote('');
    load();
    return () => { current.current += 1; };
  }, [load, status]);

  // An email on its way: look again a few times, then leave it.
  const tries = useRef(0);
  const waiting = !!data?.emails.some((e) => WORKING.includes(e.status));
  useEffect(() => {
    if (!waiting) { tries.current = 0; return; }
    if (tries.current >= 5) return;
    const timer = setTimeout(() => { tries.current += 1; load(); }, 3000);
    return () => clearTimeout(timer);
  }, [waiting, data, load]);

  const sendAgain = async () => {
    setSending(true);
    setNote('');
    setProblem('');
    try {
      await guestEmailService.sendAgain(reservationId);
      setNote(t('The email is on its way.'));
      await load();
    } catch (err) {
      setProblem(apiErrorMessage(err, t('The email was not sent.')));
    } finally {
      setSending(false);
    }
  };

  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Emails to the guest')}</p>
        {canSend && data?.email_ready && data.address && ['CONFIRMED', 'CHECKED_IN', 'CANCELLED'].includes(status) && (
          <button type="button" onClick={sendAgain} disabled={sending}
            className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-60">
            {sending ? t('Sending…') : data.emails.length ? t('Send again') : t('Send now')}
          </button>
        )}
      </div>
      {data && !data.email_ready && (
        <p role="note" className="mb-2 rounded-xl bg-amber-50 px-4 py-2.5 text-xs text-amber-800">{tServer(data.email_problem)}</p>
      )}
      {data && data.email_ready && !data.address && (
        <p role="note" className="mb-2 rounded-xl bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          {t('This guest has no email address. Add one in the guest profile to send the confirmation.')}
        </p>
      )}
      {problem && <p role="alert" className="mb-2 rounded-xl bg-red-50 px-4 py-2.5 text-xs text-red-700">{problem}</p>}
      {note && <p role="status" className="mb-2 rounded-xl bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">{note}</p>}
      <div className="divide-y divide-slate-100 rounded-xl bg-slate-50">
        {!data && !problem && <p className="px-4 py-2.5 text-xs text-slate-400">{t('Loading…')}</p>}
        {data && data.emails.length === 0 && <p className="px-4 py-2.5 text-xs text-slate-500">{t('No email was sent for this booking.')}</p>}
        {data?.emails.map((e) => (
          <div key={e.id} className="px-4 py-2.5">
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-semibold text-slate-700">{t(e.kind_display)}</span>
              <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold ${emailStatusClass(e.status)}`}>{t(e.status_display)}</span>
            </div>
            <p className="mt-0.5 break-words text-[11px] text-slate-500">
              {showDate(hotelTime(e.sent_at || e.created_at), true)}
              {e.to_email && ` · ${e.to_email}`}
              {e.requested_by_name && ` · ${t('sent by {name}', { name: e.requested_by_name })}`}
            </p>
            {e.error_message && <p className="mt-0.5 break-words text-[11px] text-red-600">{tServer(e.error_message)}</p>}
          </div>
        ))}
      </div>
    </section>
  );
}
