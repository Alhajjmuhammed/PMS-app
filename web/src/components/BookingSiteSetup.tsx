'use client';

import { useCallback, useEffect, useState } from 'react';
import clsx from 'clsx';
import { Cog6ToothIcon } from '@heroicons/react/24/outline';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { ConfirmDialog, FormSection, SlideOver, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';

const BASE = '/api/v1/channels/';
const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

interface Choice { id: number; name: string; code: string }
interface Site { id: number; channel_name: string; incoming_key_set: boolean; is_active: boolean }
interface Kind {
  path: string;
  own: string;
  code: string;
  label: string;
  title: string;
  thing: string;
  things: string;
  hint: string;
  missing: string;
  /** Bookings are refused without this link. */
  needed: boolean;
}

const ROOMS: Kind = {
  path: 'room-mappings/', own: 'room_type', code: 'channel_room_code', label: 'channel_room_name',
  title: 'Room types', thing: 'room type', things: 'room types',
  hint: 'A booking from the site says only its own room code. The link tells which of your room types that is.',
  missing: 'Bookings for these cannot come in:', needed: true,
};
const RATES: Kind = {
  path: 'rate-mappings/', own: 'rate_plan', code: 'channel_rate_code', label: 'channel_rate_name',
  title: 'Rate plans', thing: 'rate plan', things: 'rate plans',
  hint: 'Used when prices are sent to the site. Bookings come in without it.',
  missing: 'Not linked:', needed: false,
};

const smallButton = 'rounded-lg px-2 py-1 text-xs font-semibold transition-colors';

function Links({ siteId, kind, choices }: { siteId: number; kind: Kind; choices: Choice[] }) {
  const [links, setLinks] = useState<any[] | null>(null);
  const [form, setForm] = useState<{ id?: number; own: string; code: string; label: string } | null>(null);
  const [removing, setRemoving] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`${BASE}${kind.path}`, { params: { property_channel: siteId, page_size: 100 } });
      setLinks(data.results ?? data);
    } catch (err) {
      setError(apiErrorMessage(err, `Failed to load the linked ${kind.things}`));
    }
  }, [siteId, kind]);
  useEffect(() => { load(); }, [load]);

  const run = async (action: () => Promise<unknown>, fallback: string) => {
    setBusy(true);
    setError('');
    try {
      await action();
      setForm(null);
      await load();
    } catch (err) {
      setError(apiErrorMessage(err, fallback));
    } finally {
      setBusy(false);
      setRemoving(null);
    }
  };

  const save = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    const code = form.code.trim();
    const body = { [kind.code]: code, [kind.label]: form.label.trim() || code };
    run(() => (form.id
      ? api.patch(`${BASE}${kind.path}${form.id}/`, body)
      : api.post(`${BASE}${kind.path}`, { ...body, property_channel: siteId, [kind.own]: Number(form.own) })),
    'The link was not saved');
  };

  const free = choices.filter((c) => !links?.some((l) => l[kind.own] === c.id));
  const name = (link: any) => link[`${kind.own}_name`];

  return (
    <FormSection title={kind.title}>
      <p className="text-sm text-slate-500">{kind.hint}</p>
      {links && links.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
          {links.map((link) => (
            <li key={link.id} className="flex items-center justify-between gap-2 px-4 py-2.5">
              <div className="min-w-0 text-sm">
                <p className="break-words font-semibold text-slate-700">{name(link)}</p>
                <p className="break-words text-xs text-slate-500">
                  On the site: <span className="font-mono">{link[kind.code]}</span>
                  {link[kind.label] !== link[kind.code] && ` (${link[kind.label]})`}
                  {!link.is_active && ', switched off'}
                </p>
              </div>
              <div className="flex flex-shrink-0 gap-1">
                <button type="button" aria-label={`Edit the link of ${name(link)}`} className={`${smallButton} text-brand-600 hover:bg-brand-50`}
                  onClick={() => setForm({ id: link.id, own: String(link[kind.own]), code: link[kind.code], label: link[kind.label] === link[kind.code] ? '' : link[kind.label] })}>
                  Edit
                </button>
                <button type="button" aria-label={`Remove the link of ${name(link)}`} className={`${smallButton} text-red-600 hover:bg-red-50`}
                  onClick={() => setRemoving(link)}>
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {links && free.length > 0 && (
        <p className={clsx('text-xs', kind.needed ? 'text-amber-800' : 'text-slate-500')}>{kind.missing} {free.map((c) => c.name).join(', ')}</p>
      )}
      {links && choices.length === 0 && <p className="text-sm text-slate-500">The hotel has no active {kind.things} yet.</p>}

      {form ? (
        <form onSubmit={save} className="space-y-3 rounded-xl bg-slate-50 p-4">
          <label className="block">
            <span className={labelClass}>Your {kind.thing} *</span>
            {form.id ? (
              <span className="text-sm font-semibold text-slate-700">{name(links?.find((l) => l.id === form.id) ?? {})}</span>
            ) : (
              <select required value={form.own} className={inputClass} onChange={(e) => setForm({ ...form, own: e.target.value })}>
                <option value="">Choose a {kind.thing}</option>
                {free.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </select>
            )}
          </label>
          <label className="block">
            <span className={labelClass}>Its code on the site *</span>
            <input required maxLength={100} value={form.code} className={`${inputClass} font-mono`}
              onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </label>
          <label className="block">
            <span className={labelClass}>Its name on the site</span>
            <input maxLength={200} value={form.label} className={inputClass}
              onChange={(e) => setForm({ ...form, label: e.target.value })} />
          </label>
          <div className="flex gap-2">
            <button type="submit" disabled={busy || !form.code.trim()} className={btnPrimary}>{busy ? 'Saving…' : 'Save link'}</button>
            <button type="button" onClick={() => setForm(null)} className={btnSecondary}>Cancel</button>
          </div>
        </form>
      ) : links && free.length > 0 && (
        <button type="button" className={btnSecondary} onClick={() => setForm({ own: '', code: '', label: '' })}>
          Link a {kind.thing}
        </button>
      )}
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}

      <ConfirmDialog
        open={!!removing} title="Remove this link?" confirmLabel="Remove" busy={busy}
        message={removing && `${name(removing)} will no longer be linked to ${removing[kind.code]} on the site.`}
        onCancel={() => setRemoving(null)}
        onConfirm={() => run(() => api.delete(`${BASE}${kind.path}${removing.id}/`), 'The link was not removed')}
      />
    </FormSection>
  );
}

interface NewKey { secret: string; path: string; signature_header: string }

/** The key for incoming bookings. The server tells it once, so it lives only in this state. */
function IncomingKey({ site }: { site: Site }) {
  const [hasKey, setHasKey] = useState(site.incoming_key_set);
  const [made, setMade] = useState<NewKey | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');

  const make = async () => {
    setBusy(true);
    setError('');
    try {
      const { data } = await api.post(`${BASE}property-channels/${site.id}/webhook-secret/`);
      setMade(data);
      setCopied(false);
      setHasKey(true);
    } catch (err) {
      setError(apiErrorMessage(err, 'No new key was made'));
    } finally {
      setBusy(false);
      setAsking(false);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(made!.secret);
      setCopied(true);
    } catch {
      setError('The browser did not allow copying. Select the key and copy it by hand.');
    }
  };

  return (
    <FormSection title="Key for incoming bookings">
      <p className="text-sm text-slate-500">
        The site signs every booking with this key, so nobody else can send false bookings.
        {hasKey ? ' A key is set.' : ' No key is set: bookings cannot come in.'}
      </p>
      {made && (
        <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50 p-4">
          <p className="text-sm font-semibold text-amber-900">Copy the key now. It is not shown again.</p>
          <div>
            <label htmlFor="site-key" className={labelClass}>Key</label>
            <div className="flex gap-2">
              <input id="site-key" readOnly value={made.secret} autoComplete="off" onFocus={(e) => e.target.select()}
                className={`${inputClass} min-w-0 font-mono`} />
              <button type="button" onClick={copy} className={btnSecondary}>{copied ? 'Copied' : 'Copy'}</button>
            </div>
          </div>
          <dl className="space-y-2 text-sm">
            <div>
              <dt className="text-slate-500">Address for the bookings</dt>
              <dd className="break-all font-mono text-xs text-slate-800">{API_URL.replace(/\/$/, '')}{made.path}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Header with the signature (HMAC SHA-256)</dt>
              <dd className="break-all font-mono text-xs text-slate-800">{made.signature_header}</dd>
            </div>
          </dl>
        </div>
      )}
      <button type="button" disabled={busy} className={btnSecondary} onClick={() => (hasKey ? setAsking(true) : make())}>
        {busy ? 'Working…' : hasKey ? 'Make a new key' : 'Make a key'}
      </button>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <ConfirmDialog
        open={asking} danger={false} title="Make a new key?" confirmLabel="Make a new key" busy={busy}
        message="The old key stops working at once. Bookings cannot come in until the site uses the new one."
        onCancel={() => setAsking(false)} onConfirm={make}
      />
    </FormSection>
  );
}

/** Links and key of one booking site (channels.manage). */
export default function BookingSiteSetup({ site, onClose }: { site: Site; onClose: () => void }) {
  const [choices, setChoices] = useState<{ room_types: Choice[]; rate_plans: Choice[] } | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get(`${BASE}link-choices/`).then(({ data }) => setChoices(data))
      .catch((err) => setError(apiErrorMessage(err, 'Failed to load the room types and rate plans')));
  }, []);

  return (
    <SlideOver open onClose={onClose} icon={Cog6ToothIcon} title={`Set up ${site.channel_name}`}
      subtitle="Room types, rate plans and key"
      footer={<button type="button" onClick={onClose} className={btnSecondary}>Done</button>}>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {choices && <Links siteId={site.id} kind={ROOMS} choices={choices.room_types} />}
      {choices && <Links siteId={site.id} kind={RATES} choices={choices.rate_plans} />}
      <IncomingKey site={site} />
    </SlideOver>
  );
}
