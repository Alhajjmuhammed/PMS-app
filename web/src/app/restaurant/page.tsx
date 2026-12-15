'use client';

/**
 * Room charges: the restaurants connected with the hotel and what the hotel allows. The
 * system admin makes the one-time code; the hotel's manager switches charging on and off.
 */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { format } from 'date-fns';
import { BuildingStorefrontIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import {
  ConfirmDialog, EmptyState, LoadingState, PageBody, PageHeader, SlideOver, TableCard, Toast,
  btnPrimary, btnSecondary, inputClass, labelClass,
} from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime } from '@/lib/dates';
import { formatMoney } from '@/lib/format';
import { Link as Restaurant, Overview, WaitingCharge, restaurantLink } from '@/lib/restaurantLink';
import { useAuth } from '@/contexts/AuthContext';

const when = (time: string | null) => (time ? format(hotelTime(time), 'dd MMM yyyy, HH:mm') : '');
const STATE: Record<Restaurant['state'], [string, string]> = {
  connected: ['Connected', 'bg-emerald-100 text-emerald-700'],
  waiting: ['Waiting for the code', 'bg-amber-100 text-amber-800'],
  disconnected: ['Disconnected', 'bg-slate-100 text-slate-600'],
};

/** The code is told once: it lives only in this panel. */
function CodePanel({ code, until, onClose }: { code: string; until: string; onClose: () => void }) {
  const [copied, setCopied] = useState('');
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied('Copied');
    } catch {
      setCopied('Select the code and copy it by hand');
    }
  };
  return (
    <SlideOver open onClose={onClose} icon={BuildingStorefrontIcon} title="Connection code" subtitle="Shown only once"
      footer={<button type="button" onClick={onClose} className={btnPrimary}>I have copied it</button>}>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-600">
        <li>Copy this code.</li>
        <li>In the restaurant system, open the restaurant and choose to connect a hotel.</li>
        <li>Paste the code there.</li>
      </ol>
      <textarea readOnly rows={6} value={code} aria-label="Connection code" onFocus={(e) => e.target.select()}
        className={`${inputClass} break-all font-mono text-xs`} />
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={copy} className={btnSecondary}>Copy code</button>
        <span role="status" className="text-sm text-emerald-700">{copied}</span>
      </div>
      <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        The code works once, until {when(until)}. Give it only to the person who sets up the restaurant. After you close this panel it cannot be shown again; you can make a new one.
      </p>
    </SlideOver>
  );
}

function Settings({ data, onSaved }: { data: Overview; onSaved: (o: Overview, msg: string) => void }) {
  const [enabled, setEnabled] = useState(data.settings.enabled);
  const [limit, setLimit] = useState(data.settings.stay_limit ?? '');
  const [receipt, setReceipt] = useState(data.settings.receipt_by);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      onSaved(await restaurantLink.save({ enabled, stay_limit: limit.trim() || null, receipt_by: receipt }), 'Settings saved');
    } catch (err) {
      setError(apiErrorMessage(err, 'The settings were not saved.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-4 rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
      {!data.settings.enabled && (
        <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Room charges are switched off. The restaurant cannot charge orders to rooms until you switch them on here and save.
        </p>
      )}
      <label className="flex cursor-pointer items-start gap-3">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)}
          className="mt-0.5 h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-400" />
        <span>
          <span className="block text-sm font-semibold text-slate-800">Guests may charge restaurant orders to their room</span>
          <span className="block text-sm text-slate-500">The order goes on the guest&apos;s hotel bill and is paid at check-out.</span>
        </span>
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className={labelClass}>Limit for each stay ({data.currency})</span>
          <input inputMode="decimal" value={limit} placeholder="No limit" className={inputClass}
            onChange={(e) => setLimit(e.target.value)} />
          <span className="mt-1 block text-xs text-slate-500">All restaurant charges of one stay together. Empty: no limit.</span>
        </label>
        <label className="block">
          <span className={labelClass}>Fiscal receipt issued by</span>
          <select value={receipt} className={inputClass} onChange={(e) => setReceipt(e.target.value as 'restaurant' | 'hotel')}>
            <option value="restaurant">Restaurant</option>
            <option value="hotel">Hotel</option>
          </select>
          <span className="mt-1 block text-xs text-slate-500">Printed on the guest&apos;s bill below the restaurant charges.</span>
        </label>
      </div>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <button type="submit" disabled={saving} className={btnPrimary}>{saving ? 'Saving…' : 'Save'}</button>
    </form>
  );
}

export default function RestaurantPage() {
  const { user, refreshUser, isSystemAdmin } = useAuth();
  const [data, setData] = useState<Overview | null>(null);
  const [noPlan, setNoPlan] = useState(false);
  const [error, setError] = useState('');
  const [code, setCode] = useState<{ code: string; valid_until: string } | null>(null);
  const [busy, setBusy] = useState('');
  const [tested, setTested] = useState<Record<number, { ok: boolean; enabled: boolean; message: string }>>({});
  const [ending, setEnding] = useState<{ link: Restaurant; message: string; waiting: WaitingCharge[]; confirm: boolean } | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    setError('');
    try {
      setData(await restaurantLink.overview());
    } catch (err: any) {
      if (err?.response?.status === 404) setNoPlan(true);
      else setError(apiErrorMessage(err, 'Could not load the room charges.'));
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  // The first restaurant has just used its code: the other pages of the connection open now.
  const connected = !!data?.links.some((l) => l.connected_at);
  const known = !!user?.restaurant_link;
  useEffect(() => { if (connected && !known) refreshUser(); }, [connected, known, refreshUser]);

  const say = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const run = async (name: string, action: () => Promise<void>, fallback: string) => {
    setBusy(name);
    setError('');
    try {
      await action();
    } catch (err) {
      setError(apiErrorMessage(err, fallback));
    } finally {
      setBusy('');
    }
  };

  const makeCode = (link?: Restaurant) => run('code', async () => {
    setCode(await restaurantLink.newCode(link?.id));
    await load();
  }, 'No code was made.');

  const test = (link: Restaurant) => run(`test${link.id}`, async () => {
    const answer = await restaurantLink.test(link.id);
    setTested((all) => ({ ...all, [link.id]: answer }));
  }, 'The connection was not tested.');

  const disconnect = async () => {
    if (!ending) return;
    setBusy('end');
    try {
      await restaurantLink.disconnect(ending.link.id, ending.confirm);
      setEnding(null);
      say('Restaurant disconnected');
      await load();
      refreshUser();
    } catch (err: any) {
      const answer = err?.response?.data;
      if (answer?.code === 'CONFIRM') setEnding({ ...ending, message: answer.error, waiting: answer.waiting, confirm: true });
      else {
        setEnding(null);
        setError(apiErrorMessage(err, 'The restaurant was not disconnected.'));
      }
    } finally {
      setBusy('');
    }
  };

  return (
    <Layout title="Room charges">
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={BuildingStorefrontIcon} title="Room charges" subtitle="Restaurant orders that guests put on their hotel bill"
          actions={data && <>
            {data.can_see_statement && known && <Link href="/restaurant-charges" className={btnSecondary}>Statement</Link>}
            {data.can_connect && (
              <button type="button" disabled={!!busy} onClick={() => makeCode()} className={btnPrimary}>Connect a restaurant</button>
            )}
          </>} />
        {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        {!data && !error && !noPlan && <LoadingState />}
        {noPlan && (
          <TableCard>
            <EmptyState icon={BuildingStorefrontIcon} title="This hotel does not use room charges"
              text={isSystemAdmin ? 'Choose the plan "All in one" first.' : undefined}
              action={isSystemAdmin ? <Link href="/plan" className={btnPrimary}>Open the plan</Link> : undefined} />
          </TableCard>
        )}
        {data && <>
          {data.links.length === 0 ? (
            <TableCard>
              <EmptyState icon={BuildingStorefrontIcon} title="No restaurant is connected"
                text="Make a code here and paste it in the restaurant system." />
            </TableCard>
          ) : (
            <ul className="space-y-3">
              {data.links.map((link) => {
                const [text, tone] = STATE[link.state];
                const result = tested[link.id];
                return (
                  <li key={link.id} className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 font-semibold text-slate-800">
                          <span className="break-words">{link.name || 'New restaurant'}</span>
                          <span className={clsx('rounded-full px-2 py-0.5 text-xs font-bold', tone)}>{text}</span>
                        </p>
                        {link.address && <p className="mt-1 break-all text-xs text-slate-500">{link.address}</p>}
                        <p className="mt-1 text-xs text-slate-500">
                          {link.state === 'connected' && `Connected ${when(link.connected_at)}. Currency ${link.currency}.${link.last_call_at ? ` Last call ${when(link.last_call_at)}.` : ''}`}
                          {link.state === 'disconnected' && `Disconnected ${when(link.disconnected_at)}. Its charges stay on the bills.`}
                          {link.state === 'waiting' && `The code works until ${when(link.code_until)}.`}
                          {link.state !== 'waiting' && link.code_until && ` A new code is waiting until ${when(link.code_until)}.`}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {link.state === 'connected' && (
                          <button type="button" disabled={!!busy} onClick={() => test(link)} className={btnSecondary}>
                            {busy === `test${link.id}` ? 'Testing…' : 'Test'}
                          </button>
                        )}
                        {data.can_connect && (
                          <button type="button" disabled={!!busy} onClick={() => makeCode(link)} className={btnSecondary}>New code</button>
                        )}
                        {data.can_connect && link.state === 'connected' && (
                          <button type="button" disabled={!!busy} className={`${btnSecondary} !text-red-600`}
                            onClick={() => setEnding({ link, message: `${link.name} can no longer charge orders to rooms. Charges that are on bills stay there.`, waiting: [], confirm: false })}>
                            Disconnect
                          </button>
                        )}
                      </div>
                    </div>
                    {result && (
                      <p role="status" className={clsx('mt-3 rounded-lg px-3 py-2 text-sm',
                        !result.ok ? 'bg-red-50 text-red-700' : result.enabled ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800')}>
                        {result.message}
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {connected && (
            <Settings data={data} onSaved={(next, msg) => { setData(next); say(msg); }} />
          )}
        </>}
      </PageBody>
      {code && <CodePanel code={code.code} until={code.valid_until} onClose={() => setCode(null)} />}
      <ConfirmDialog open={!!ending} title={ending?.confirm ? 'Disconnect anyway?' : 'Disconnect this restaurant?'}
        confirmLabel={ending?.confirm ? 'Disconnect anyway' : 'Disconnect'} busy={busy === 'end'}
        message={ending && <>
          {ending.message}
          {ending.waiting.length > 0 && (
            <span className="mt-2 block">
              {ending.waiting.map((w) => (
                <span key={w.key} className="block">Order {w.order_number}: {formatMoney(w.amount, w.currency)}</span>
              ))}
            </span>
          )}
        </>}
        onCancel={() => setEnding(null)} onConfirm={disconnect} />
    </Layout>
  );
}
