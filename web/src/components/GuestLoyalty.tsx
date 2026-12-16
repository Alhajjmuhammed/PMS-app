'use client';

/** Loyalty of one guest: joining, points and what they are worth, level, history, points given or taken by hand. */
import { useCallback, useEffect, useState } from 'react';
import { DetailSection, FormSection, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { t, tServer } from '@/lib/i18n';
import { sendError, sendOnce } from '@/lib/requestKey';

interface Dashboard {
  joined: boolean;
  program: { id: number; name: string; currency: string; point_value: string | null; spend_per_point: string | null } | null;
  worth: string | null;
  level: { name: string; benefits: string; discount_percentage: string } | null;
  next_level: { name: string; min_points: number } | null;
  loyalty_number: string;
  loyalty_points: number;
  recent_transactions: Line[];
}
interface Line {
  id: number; points: number; description: string; balance_after: number; created_at: string;
  transaction_type: string; created_by_name: string;
}

export const showPoints = (n: number): string => n.toLocaleString('en-US');

export default function GuestLoyalty({ guestId, onChange }: { guestId: number; onChange?: () => void }) {
  const { can } = usePermissions();
  const [data, setData] = useState<Dashboard | null>(null);
  const [lines, setLines] = useState<Line[] | null>(null);   // the whole history, when asked for
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [form, setForm] = useState<'join' | 'give' | 'take' | null>(null);
  const [number, setNumber] = useState('');
  const [points, setPoints] = useState('');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const url = `/api/v1/guests/${guestId}/loyalty`;

  const load = useCallback(() => api.get<Dashboard>(`${url}/dashboard/`).then((r) => { setData(r.data); setLines(null); })
    .catch((err) => setMessage({ text: apiErrorMessage(err, t('The points could not be loaded.')), ok: false })), [url]);
  useEffect(() => { setData(null); setMessage(null); setForm(null); load(); }, [load]);

  const open = (which: typeof form) => { setForm(which); setPoints(''); setReason(''); setNumber(''); setMessage(null); };
  const run = async (text: string, call: () => Promise<unknown>) => {
    setSaving(true);
    setMessage(null);
    try {
      await call();
      setForm(null);
      setMessage({ text, ok: true });
      await load();
      onChange?.();
    } catch (err) {
      setMessage({ text: sendError(err, t('This was not saved.')), ok: false });
    } finally {
      setSaving(false);
    }
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (form === 'join') return run(t('The guest has joined.'), () => api.post(`${url}/join/`, number.trim() ? { loyalty_number: number.trim() } : {}));
    const path = form === 'give' ? 'earn' : 'redeem';
    return run(form === 'give' ? t('Points given') : t('Points taken'), () => sendOnce(`points:${guestId}:${path}`, (key) =>
      api.post(`${url}/${path}/`, { points, description: reason.trim(), idempotency_key: key })));
  };
  const leave = () => run(t('The guest has left the program.'), () => api.delete(`${url}/join/`));
  const all = () => api.get(`${url}/transactions/`, { params: { page_size: 200 } }).then((r) => setLines(r.data.results ?? r.data))
    .catch((err) => setMessage({ text: apiErrorMessage(err, t('The points could not be loaded.')), ok: false }));

  const note = message && (
    <p role={message.ok ? 'status' : 'alert'} className={`text-sm ${message.ok ? 'text-emerald-700' : 'text-red-600'}`}>{message.text}</p>
  );
  if (!data) return note;
  const { program } = data;
  const shown = lines ?? data.recent_transactions;
  if (!program && !data.loyalty_points && !shown.length) return null;   // the hotel has no program

  return (
    <div className="space-y-3">
      <DetailSection title={t('Loyalty')} rows={[
        [t('Program'), program?.name ?? t('No program is on')],
        ...(data.joined ? [[t('Loyalty number'), data.loyalty_number] as [string, string]] : []),
        ...(data.joined || data.loyalty_points ? [
          [t('Points'), data.worth !== null && program ? t('{points} (pays {amount})', { points: showPoints(data.loyalty_points), amount: formatMoney(data.worth, program.currency) }) : showPoints(data.loyalty_points)],
          [t('Level'), data.level?.name ?? '—'],
        ] as [string, string][] : []),
        ...(data.next_level && data.joined ? [[t('Next level'), t('{name} from {points} points', { name: data.next_level.name, points: showPoints(data.next_level.min_points) })] as [string, string]] : []),
      ]} />
      {data.level?.benefits && <p className="text-sm text-slate-600">{data.level.benefits}</p>}
      {!data.joined && program && <p className="text-sm text-slate-600">{program.spend_per_point ? t('This guest has not joined, so stays give no points.') : t('This guest has not joined.')}</p>}
      {note}

      {!form && program && (
        <div className="flex flex-wrap gap-2">
          {!data.joined && can('loyalty.redeem') && <button type="button" onClick={() => open('join')} className={btnPrimary}>{t('Join the program')}</button>}
          {can('loyalty.adjust') && <button type="button" onClick={() => open('give')} className={btnSecondary}>{t('Give points')}</button>}
          {can('loyalty.redeem') && data.loyalty_points > 0 && <button type="button" onClick={() => open('take')} className={btnSecondary}>{t('Take points')}</button>}
          {data.joined && can('loyalty.redeem') && data.loyalty_points === 0 && (
            <button type="button" onClick={leave} disabled={saving} className={btnSecondary}>{t('Leave the program')}</button>
          )}
        </div>
      )}
      {form && (
        <form onSubmit={submit} className="space-y-3 rounded-xl border border-slate-200 p-4">
          {form === 'join' ? (
            <div>
              <label className={labelClass} htmlFor="loyalty-number">{t('Number of the guest\'s card')}</label>
              <input id="loyalty-number" value={number} maxLength={50} onChange={(e) => setNumber(e.target.value)}
                placeholder={t('Empty = make a new number')} className={inputClass} />
            </div>
          ) : <>
            <div>
              <label className={labelClass} htmlFor="loyalty-points">{form === 'give' ? t('Points to give *') : t('Points to take *')}</label>
              <input id="loyalty-points" type="number" required min={1} step={1} max={form === 'take' ? data.loyalty_points : undefined}
                value={points} onChange={(e) => setPoints(e.target.value)} className={inputClass} />
              {form === 'take' && <p className="mt-1 text-xs text-slate-500">{t('To pay a bill with points, use "Loyalty points" as the payment on the bill.')}</p>}
            </div>
            <div>
              <label className={labelClass} htmlFor="loyalty-reason">{t('Reason *')}</label>
              <input id="loyalty-reason" required value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} className={inputClass} />
            </div>
          </>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setForm(null)} className={btnSecondary}>{t('Cancel')}</button>
            <button type="submit" disabled={saving} className={btnPrimary}>{saving ? t('Saving…') : form === 'join' ? t('Join') : t('Save')}</button>
          </div>
        </form>
      )}

      {shown.length > 0 && (
        <FormSection title={t('History of the points')}>
          <ul className="divide-y divide-slate-100 rounded-xl bg-slate-50">
            {shown.map((line) => (
              <li key={line.id} className="flex items-start justify-between gap-4 px-4 py-2.5">
                <div className="min-w-0 text-xs text-slate-500">
                  <p className="break-words text-sm text-slate-700">{tServer(line.description)}</p>
                  <p>{showDate(hotelTime(line.created_at), true)}{line.created_by_name ? ` · ${line.created_by_name}` : ''}</p>
                </div>
                <div className="shrink-0 text-right text-xs text-slate-500">
                  <p className={`text-sm font-semibold ${line.points < 0 ? 'text-red-600' : 'text-emerald-700'}`}>{line.points > 0 ? '+' : ''}{showPoints(line.points)}</p>
                  <p>{t('left: {points}', { points: showPoints(line.balance_after) })}</p>
                </div>
              </li>
            ))}
          </ul>
          {!lines && shown.length >= 10 && <button type="button" onClick={all} className="text-sm font-semibold text-brand-700 hover:underline">{t('Show all')}</button>}
        </FormSection>
      )}
    </div>
  );
}
