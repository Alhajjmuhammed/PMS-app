'use client';

import { useCallback, useEffect, useState } from 'react';
import clsx from 'clsx';
import { Cog6ToothIcon } from '@heroicons/react/24/outline';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { ConfirmDialog, FormSection, SlideOver, btnPrimary, btnSecondary, inputClass, labelClass } from '@/components/ui';
import { msg, t } from '@/lib/i18n';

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
  title: msg('Room types'), thing: msg('room type'), things: msg('room types'),
  hint: msg('A booking from the site says only its own room code. The link tells which of your room types that is.'),
  missing: msg('Bookings for these cannot come in:'), needed: true,
};
const RATES: Kind = {
  path: 'rate-mappings/', own: 'rate_plan', code: 'channel_rate_code', label: 'channel_rate_name',
  title: msg('Rate plans'), thing: msg('rate plan'), things: msg('rate plans'),
  hint: msg('Used when prices are sent to the site. Bookings come in without it.'),
  missing: msg('Not linked:'), needed: false,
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
      setError(apiErrorMessage(err, t('Failed to load the linked {things}', { things: t(kind.things) })));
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
    t('The link was not saved'));
  };

  const free = choices.filter((c) => !links?.some((l) => l[kind.own] === c.id));
  const name = (link: any) => link[`${kind.own}_name`];

  return (
    <FormSection title={t(kind.title)}>
      <p className="text-sm text-slate-500">{t(kind.hint)}</p>
      {links && links.length > 0 && (
        <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200">
          {links.map((link) => (
            <li key={link.id} className="flex items-center justify-between gap-2 px-4 py-2.5">
              <div className="min-w-0 text-sm">
                <p className="break-words font-semibold text-slate-700">{name(link)}</p>
                <p className="break-words text-xs text-slate-500">
                  {t('On the site:')}{' '}<span className="font-mono">{link[kind.code]}</span>
                  {link[kind.label] !== link[kind.code] && ` (${link[kind.label]})`}
                  {!link.is_active && `, ${t('switched off')}`}
                </p>
              </div>
              <div className="flex flex-shrink-0 gap-1">
                <button type="button" aria-label={t('Edit the link of {name}', { name: name(link) })} className={`${smallButton} text-brand-600 hover:bg-brand-50`}
                  onClick={() => setForm({ id: link.id, own: String(link[kind.own]), code: link[kind.code], label: link[kind.label] === link[kind.code] ? '' : link[kind.label] })}>
                  {t('Edit')}
                </button>
                <button type="button" aria-label={t('Remove the link of {name}', { name: name(link) })} className={`${smallButton} text-red-600 hover:bg-red-50`}
                  onClick={() => setRemoving(link)}>
                  {t('Remove')}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {links && free.length > 0 && (
        <p className={clsx('text-xs', kind.needed ? 'text-amber-800' : 'text-slate-500')}>{t(kind.missing)} {free.map((c) => c.name).join(', ')}</p>
      )}
      {links && choices.length === 0 && <p className="text-sm text-slate-500">{t('The hotel has no active {things} yet.', { things: t(kind.things) })}</p>}

      {form ? (
        <form onSubmit={save} className="space-y-3 rounded-xl bg-slate-50 p-4">
          <label className="block">
            <span className={labelClass}>{t('Your {thing} *', { thing: t(kind.thing) })}</span>
            {form.id ? (
              <span className="text-sm font-semibold text-slate-700">{name(links?.find((l) => l.id === form.id) ?? {})}</span>
            ) : (
              <select required value={form.own} className={inputClass} onChange={(e) => setForm({ ...form, own: e.target.value })}>
                <option value="">{t('Choose a {thing}', { thing: t(kind.thing) })}</option>
                {free.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </select>
            )}
          </label>
          <label className="block">
            <span className={labelClass}>{t('Its code on the site *')}</span>
            <input required maxLength={100} value={form.code} className={`${inputClass} font-mono`}
              onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </label>
          <label className="block">
            <span className={labelClass}>{t('Its name on the site')}</span>
            <input maxLength={200} value={form.label} className={inputClass}
              onChange={(e) => setForm({ ...form, label: e.target.value })} />
          </label>
          <div className="flex gap-2">
            <button type="submit" disabled={busy || !form.code.trim()} className={btnPrimary}>{busy ? t('Saving…') : t('Save link')}</button>
            <button type="button" onClick={() => setForm(null)} className={btnSecondary}>{t('Cancel')}</button>
          </div>
        </form>
      ) : links && free.length > 0 && (
        <button type="button" className={btnSecondary} onClick={() => setForm({ own: '', code: '', label: '' })}>
          {t('Link a {thing}', { thing: t(kind.thing) })}
        </button>
      )}
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}

      <ConfirmDialog
        open={!!removing} title={t('Remove this link?')} confirmLabel={t('Remove')} busy={busy}
        message={removing && t('{name} will no longer be linked to {code} on the site.', { name: name(removing), code: removing[kind.code] })}
        onCancel={() => setRemoving(null)}
        onConfirm={() => run(() => api.delete(`${BASE}${kind.path}${removing.id}/`), t('The link was not removed'))}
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
      setError(apiErrorMessage(err, t('No new key was made')));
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
      setError(t('The browser did not allow copying. Select the key and copy it by hand.'));
    }
  };

  return (
    <FormSection title={t('Key for incoming bookings')}>
      <p className="text-sm text-slate-500">
        {t('The site signs every booking with this key, so nobody else can send false bookings.')}{' '}
        {hasKey ? t('A key is set.') : t('No key is set: bookings cannot come in.')}
      </p>
      {made && (
        <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50 p-4">
          <p className="text-sm font-semibold text-amber-900">{t('Copy the key now. It is not shown again.')}</p>
          <div>
            <label htmlFor="site-key" className={labelClass}>{t('Key')}</label>
            <div className="flex gap-2">
              <input id="site-key" readOnly value={made.secret} autoComplete="off" onFocus={(e) => e.target.select()}
                className={`${inputClass} min-w-0 font-mono`} />
              <button type="button" onClick={copy} className={btnSecondary}>{copied ? t('Copied') : t('Copy')}</button>
            </div>
          </div>
          <dl className="space-y-2 text-sm">
            <div>
              <dt className="text-slate-500">{t('Address for the bookings')}</dt>
              <dd className="break-all font-mono text-xs text-slate-800">{API_URL.replace(/\/$/, '')}{made.path}</dd>
            </div>
            <div>
              <dt className="text-slate-500">{t('Header with the signature (HMAC SHA-256)')}</dt>
              <dd className="break-all font-mono text-xs text-slate-800">{made.signature_header}</dd>
            </div>
          </dl>
        </div>
      )}
      <button type="button" disabled={busy} className={btnSecondary} onClick={() => (hasKey ? setAsking(true) : make())}>
        {busy ? t('Working…') : hasKey ? t('Make a new key') : t('Make a key')}
      </button>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <ConfirmDialog
        open={asking} danger={false} title={t('Make a new key?')} confirmLabel={t('Make a new key')} busy={busy}
        message={t('The old key stops working at once. Bookings cannot come in until the site uses the new one.')}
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
      .catch((err) => setError(apiErrorMessage(err, t('Failed to load the room types and rate plans'))));
  }, []);

  return (
    <SlideOver open onClose={onClose} icon={Cog6ToothIcon} title={t('Set up {channel_name}', { channel_name: site.channel_name })}
      subtitle={t('Room types, rate plans and key')}
      footer={<button type="button" onClick={onClose} className={btnSecondary}>{t('Done')}</button>}>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {choices && <Links siteId={site.id} kind={ROOMS} choices={choices.room_types} />}
      {choices && <Links siteId={site.id} kind={RATES} choices={choices.rate_plans} />}
      <IncomingKey site={site} />
    </SlideOver>
  );
}
