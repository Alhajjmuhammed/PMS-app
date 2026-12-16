'use client';

/** A guest at the desk without a booking: name, stay, room and payment on one screen, saved all at once. */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import { CheckCircleIcon, UserPlusIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import PaymentFields, { EMPTY_PAYMENT, PaymentForm, paymentBody } from '@/components/billing/PaymentFields';
import {
  EmptyState, FormSection, LoadingState, PageBody, PageHeader, btnPrimary, btnSecondary, inputClass, labelClass,
} from '@/components/ui';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { parseLocalDate, showDate } from '@/lib/dates';
import { formatMoney, hasDecimals } from '@/lib/format';
import { msg, t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import type { PaymentMethodOption, PaymentOptions } from '@/lib/payments';
import { sendError, sendOnce } from '@/lib/requestKey';
import { isRouteAllowed } from '@/lib/routes';
import type { SecondCurrency } from '@/lib/secondCurrency';

interface Price { nights: { date: string; rate: string }[]; subtotal: string; tax: string; total: string }
interface TypeChoice {
  id: number; name: string; max_occupancy: number; free: number;
  rooms: { id: number; room_number: string; clean: boolean }[];
  price: Price | null; no_price: string; second_currency: SecondCurrency | null;
}
interface Choices {
  check_in_date: string; check_out_date: string; currency: string; types: TypeChoice[];
  billing: boolean; methods: PaymentMethodOption[];
}
interface Match { id: number; first_name: string; last_name: string; phone: string; is_blacklisted?: boolean }
interface Done {
  id: number; reservation_id: number; confirmation_number: string; guest_name: string; room_number: string;
  check_out_date: string; folio_id: number | null; currency: string; paid: string;
}

const URL = '/api/v1/frontdesk/walk-ins/check-in/';
const ID_TYPES = [
  { value: 'PASSPORT', label: msg('Passport') },
  { value: 'NATIONAL_ID', label: msg('National ID') },
  { value: 'DRIVING_LICENSE', label: msg("Driver's License") },
  { value: 'RESIDENCE_PERMIT', label: msg('Residence Permit') },
  { value: 'OTHER', label: msg('Other') },
];
const EMPTY = { first_name: '', last_name: '', phone: '', id_type: '', id_number: '' };
const EMPTY_STAY = { nights: '1', adults: '1', children: '0', rate: '' };
const card = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-5';
const note = 'rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800';

export default function WalkInPage() {
  const { user, permissions, can } = useAuth();
  const [person, setPerson] = useState(EMPTY);
  const [chosen, setChosen] = useState<Match | null>(null);
  const [matches, setMatches] = useState<Match[]>([]);
  const [asked, setAsked] = useState(false);          // the server asked: is it one of these?
  const searching = useRef(0);                        // an answer to an older search is not shown
  const [otherPerson, setOtherPerson] = useState(false);
  const [stay, setStay] = useState(EMPTY_STAY);
  const [choices, setChoices] = useState<Choices | null>(null);
  const [loading, setLoading] = useState(true);
  const [typeId, setTypeId] = useState<number | null>(null);
  const [roomId, setRoomId] = useState('');
  const [dirtyOk, setDirtyOk] = useState(false);
  const [pay, setPay] = useState(false);
  const [payment, setPayment] = useState<PaymentForm>(EMPTY_PAYMENT);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');     // gone as soon as the rooms are there
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState<Done | null>(null);
  const [round, setRound] = useState(0);              // raise it to ask for rooms and prices again

  const { nights, adults, children, rate } = stay;
  const stayOk = Number(nights) >= 1 && Number(adults) >= 1 && children !== '' && Number(children) >= 0;

  /* rooms and prices of this stay */
  useEffect(() => {
    if (!stayOk || done) return;
    let here = true;
    setLoading(true);
    const timer = setTimeout(() => {
      api.get<Choices>(URL, { params: { nights, adults, children, ...(rate !== '' ? { rate } : {}) } })
        .then(({ data }) => { if (here) { setChoices(data); setLoadError(''); } })
        .catch((err) => { if (here) { setChoices(null); setLoadError(apiErrorMessage(err, t('The free rooms could not be loaded.'))); } })
        .finally(() => { if (here) setLoading(false); });
    }, 300);
    return () => { here = false; clearTimeout(timer); };
  }, [stayOk, nights, adults, children, rate, round, done]);

  const type = choices?.types.find((x) => x.id === typeId) ?? null;
  const room = type?.rooms.find((r) => String(r.id) === roomId) ?? null;
  const usable = (x: TypeChoice) => x.free > 0 && x.rooms.length > 0 && !!x.price;
  // the choice may be gone in the new list
  useEffect(() => {
    if (!choices) return;
    const now = choices.types.find((x) => x.id === typeId);
    if (!now || !usable(now)) { setTypeId(null); setRoomId(''); return; }
    // another room than the one ticked as "not clean, all the same"
    if (!now.rooms.some((r) => String(r.id) === roomId)) { setRoomId(String(now.rooms[0].id)); setDirtyOk(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choices]);

  /* guests the hotel already knows, while the name or the phone is typed */
  const phone = person.phone.replace(/\D/g, '').length >= 7 ? person.phone.trim() : '';
  const name = [person.last_name.trim(), person.first_name.trim()].find((x) => x.length >= 3) ?? '';
  const mayFind = can('guests.view');
  useEffect(() => {
    if (chosen || asked || !mayFind) return;
    const wanted = [phone, name].filter(Boolean);
    if (!wanted.length) { setMatches([]); return; }
    const mine = ++searching.current;
    const timer = setTimeout(() => {
      Promise.all(wanted.map((q) => api.get('/api/v1/guests/search/', { params: { q } })))
        .then((answers) => {
          const all: Match[] = answers.flatMap((r) => r.data.results ?? []);
          if (mine === searching.current) setMatches(all.filter((m, i) => all.findIndex((x) => x.id === m.id) === i).slice(0, 5));
        })
        .catch(() => { if (mine === searching.current) setMatches([]); });   // a help only: the server checks the number again
    }, 350);
    return () => { searching.current += 1; clearTimeout(timer); };
  }, [phone, name, chosen, asked, mayFind]);

  const field = (key: keyof typeof EMPTY) => ({
    id: `walk-${key}`,
    value: person[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
      const { value } = e.target;
      setPerson((p) => ({ ...p, [key]: value }));
      if (key === 'phone') { setOtherPerson(false); setAsked(false); }
    },
  });
  const stayField = (key: keyof typeof EMPTY_STAY) => ({
    id: `walk-${key}`,
    value: stay[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => { const { value } = e.target; setStay((s) => ({ ...s, [key]: value })); },
  });

  const choose = (m: Match) => { searching.current += 1; setChosen(m); setMatches([]); setAsked(false); setError(''); };
  const pickType = (x: TypeChoice) => {
    setTypeId(x.id);
    setRoomId(String(x.rooms[0].id));
    setDirtyOk(false);
    setError('');
  };

  const currency = choices?.currency;
  const money = useCallback((amount: string | number) => formatMoney(amount, currency), [currency]);
  const price = type?.price ?? null;
  const options = useMemo<PaymentOptions | undefined>(() => (choices && price ? {
    folio: 0, balance: price.total, currency: choices.currency,
    // what can really be paid, as on a bill: whole shillings
    amount_due: hasDecimals(choices.currency) ? price.total : String(Math.round(Number(price.total))), methods: choices.methods,
    second_currency: type?.second_currency ?? null, company_accounts: [],
    loyalty: { available: false, reason: '', points: 0, point_value: null, max_amount: '0' },
  } : undefined), [choices, price, type]);
  const mayPay = !!choices?.billing && can('billing.payment');

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!room || !price) { setError(t('Choose a room.')); return; }
    if (!room.clean && !dirtyOk) { setError(t('This room is not clean yet. Choose another room, or tick that the guest may go in.')); return; }
    setSaving(true);
    setError('');
    const { first_name, last_name, id_type, id_number } = person;
    try {
      const { data } = await sendOnce('walk-in', (key) => api.post<Done>(URL, {
        ...(chosen ? { guest_id: chosen.id } : {
          guest: { first_name: first_name.trim(), last_name: last_name.trim(), phone: person.phone.trim() }, same_phone_ok: otherPerson,
        }),
        room_id: room.id, nights, adults, children, ...(rate !== '' ? { rate } : {}), expected_total: price.total,
        dirty_ok: dirtyOk, ...(id_number.trim() ? { id_type, id_number: id_number.trim() } : {}),
        ...(pay && mayPay ? { payment: paymentBody(payment) } : {}), idempotency_key: key,
      }));
      setDone(data);
      window.scrollTo?.(0, 0);
    } catch (err: any) {
      const answer = err?.response?.data;
      if (answer?.code === 'GUEST_KNOWN') {
        searching.current += 1;   // a search answering just now must not clear the question
        setMatches(answer.matches ?? []);
        setAsked(true);
      }
      setError(sendError(err, t('The guest was not checked in.')));
      setRound((n) => n + 1);   // the room may be taken by now, or the price is another one
    } finally {
      setSaving(false);
    }
  };

  const next = () => {
    setPerson(EMPTY); setChosen(null); setMatches([]); setAsked(false); setOtherPerson(false); setStay(EMPTY_STAY);
    setTypeId(null); setRoomId(''); setDirtyOk(false); setPay(false); setPayment(EMPTY_PAYMENT); setError(''); setDone(null);
    setChoices(null);
  };

  const errorBox = (error || loadError) && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error || loadError}</p>;
  const header = <PageHeader icon={UserPlusIcon} title={t('Walk-in guest')} subtitle={t('A guest without a booking: straight into a room')} />;

  if (done) {
    const allowed = (href: string) => isRouteAllowed(href, user, permissions);
    return (
      <Layout>
        <PageBody>
          {header}
          <div className={clsx(card, 'mx-auto max-w-lg space-y-4 text-center')}>
            <CheckCircleIcon className="mx-auto h-14 w-14 text-emerald-600" />
            <h2 className="text-xl font-bold text-slate-900">{t('{guest} is in room {number}', { guest: done.guest_name, number: done.room_number })}</h2>
            <p className="text-sm text-slate-600">
              {t('Booking {number} · until {date}', { number: done.confirmation_number, date: showDate(parseLocalDate(done.check_out_date)) })}
              {Number(done.paid) > 0 && <><br />{t('Paid: {amount}', { amount: formatMoney(done.paid, done.currency) })}</>}
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              <button type="button" onClick={next} className={btnPrimary}>{t('Next walk-in guest')}</button>
              {done.folio_id && allowed('/billing/1') && <Link href={`/billing/${done.folio_id}`} className={btnSecondary}>{t('Open the bill')}</Link>}
              {allowed('/reservations') && <Link href={`/reservations?view=${done.reservation_id}`} className={btnSecondary}>{t('Open the booking')}</Link>}
            </div>
          </div>
        </PageBody>
      </Layout>
    );
  }

  return (
    <Layout>
      <PageBody>
        {header}
        <form onSubmit={save} data-unsaved className="grid items-start gap-5 lg:grid-cols-2">
          <div className="space-y-5">
            {/* ── guest ── */}
            <div className={card}>
              <FormSection title={t('Guest')}>
                {chosen ? (
                  <div className="flex items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50 px-4 py-3">
                    <div className="min-w-0 text-sm">
                      <p className="font-semibold text-slate-800">{chosen.first_name} {chosen.last_name}</p>
                      <p className="text-slate-600">{chosen.phone} · {t('guest of the hotel')}</p>
                    </div>
                    <button type="button" onClick={() => setChosen(null)} className="text-sm font-semibold text-brand-700 hover:underline">{t('Change')}</button>
                  </div>
                ) : (
                  <>
                    <div>
                      <label className={labelClass} htmlFor="walk-phone">{t('Phone *')}</label>
                      <input {...field('phone')} type="tel" required maxLength={20} autoFocus placeholder="0712 345 678" className={inputClass} />
                    </div>
                    <div className="grid grid-cols-2 items-end gap-3">
                      <div>
                        <label className={labelClass} htmlFor="walk-first_name">{t('First Name *')}</label>
                        <input {...field('first_name')} required maxLength={100} className={inputClass} />
                      </div>
                      <div>
                        <label className={labelClass} htmlFor="walk-last_name">{t('Last Name *')}</label>
                        <input {...field('last_name')} required maxLength={100} className={inputClass} />
                      </div>
                    </div>
                  </>
                )}
                {!chosen && matches.length > 0 && !otherPerson && (
                  <div className={clsx('rounded-xl border p-3', asked ? 'border-amber-300 bg-amber-50' : 'border-slate-200 bg-slate-50')}>
                    <p className="mb-2 text-sm font-semibold text-slate-700">{asked ? t('This phone number is known. Is it this guest?') : t('Has the guest been here before?')}</p>
                    <ul className="space-y-1.5">
                      {matches.map((m) => (
                        <li key={m.id} className="flex items-center justify-between gap-3 rounded-lg bg-white px-3 py-2 text-sm">
                          <span className="min-w-0">
                            <span className="font-semibold text-slate-800">{m.first_name} {m.last_name}</span>{' '}
                            <span className="text-slate-500">{m.phone}</span>
                            {m.is_blacklisted && <span className="ml-1 rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-700">{t('Blacklisted')}</span>}
                          </span>
                          <button type="button" onClick={() => choose(m)} className="shrink-0 rounded-lg border border-brand-200 px-3 py-1.5 text-sm font-semibold text-brand-700 hover:bg-brand-50">{t('Yes, this one')}</button>
                        </li>
                      ))}
                    </ul>
                    {asked && (
                      <button type="button" onClick={() => { setOtherPerson(true); setError(''); }} className="mt-2 text-sm font-semibold text-slate-600 underline">
                        {t('No, somebody else with the same number')}
                      </button>
                    )}
                  </div>
                )}
                {chosen?.is_blacklisted && <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm font-semibold text-red-700">{t('⚠ This guest is blacklisted')}</p>}
                <div className="grid grid-cols-2 items-end gap-3">
                  <div>
                    <label className={labelClass} htmlFor="walk-id_type">{t('ID Type')}</label>
                    <select {...field('id_type')} required={!!person.id_number.trim()} className={inputClass}>
                      <option value="">{t('— Select —')}</option>
                      {ID_TYPES.map((o) => <option key={o.value} value={o.value}>{t(o.label)}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="walk-id_number">{t('ID Number')}</label>
                    <input {...field('id_number')} maxLength={50} className={clsx(inputClass, 'font-mono')} />
                  </div>
                </div>
                <p className="text-xs text-slate-500">{t('Fill in the ID if your hotel asks for it.')}</p>
              </FormSection>
            </div>

            {/* ── stay ── */}
            <div className={card}>
              <FormSection title={t('Stay')}>
                <div className="grid grid-cols-3 items-end gap-3">
                  <div>
                    <label className={labelClass} htmlFor="walk-nights">{t('Nights')}</label>
                    <input {...stayField('nights')} type="number" required min={1} max={365} className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="walk-adults">{t('Adults')}</label>
                    <input {...stayField('adults')} type="number" required min={1} max={50} className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="walk-children">{t('Children')}</label>
                    <input {...stayField('children')} type="number" required min={0} max={50} className={inputClass} />
                  </div>
                </div>
                {choices && stayOk && (
                  <p className="text-sm text-slate-600">
                    {tNodes('From today until {date}', { date: <strong>{showDate(parseLocalDate(choices.check_out_date))}</strong> })}
                  </p>
                )}
                <div>
                  <label className={labelClass} htmlFor="walk-rate">{t('Agreed price per night before tax ({currency})', { currency: currency ?? '' })}</label>
                  <input {...stayField('rate')} type="number" min={0} step={currency && !hasDecimals(currency) ? 1 : 0.01}
                    placeholder={t("Empty = the hotel's price")} className={inputClass} />
                </div>
              </FormSection>
            </div>
          </div>

          <div className="space-y-5">
            {/* ── room ── */}
            <div className={card}>
              <FormSection title={t('Room')}>
                {!choices ? (loading && stayOk && <LoadingState />) : choices.types.length === 0 ? (
                  <EmptyState icon={UserPlusIcon} title={t('The hotel has no room types yet')} />
                ) : (
                  <div role="radiogroup" aria-label={t('Room type')} className={clsx('space-y-2', loading && 'opacity-60')}>
                    {choices.types.map((x) => (
                      <label key={x.id} className={clsx('flex items-center gap-3 rounded-xl border px-4 py-3 text-sm',
                        !usable(x) ? 'cursor-not-allowed border-slate-100 bg-slate-50' : x.id === typeId ? 'cursor-pointer border-brand-500 bg-brand-50' : 'cursor-pointer border-slate-200 hover:bg-slate-50')}>
                        <input type="radio" name="walk-type" disabled={!usable(x)} checked={x.id === typeId} onChange={() => pickType(x)} />
                        <span className="min-w-0 flex-1">
                          <span className={clsx('block font-semibold', usable(x) ? 'text-slate-800' : 'text-slate-500')}>{x.name}</span>
                          <span className="block text-xs text-slate-500">
                            {x.free < 1 || x.rooms.length === 0 ? t('No room free for these nights') : x.free === 1 ? t('1 free') : t('{count} free', { count: x.free })}
                            {x.max_occupancy < Number(adults) + Number(children) && ` · ${t('for {count} guests', { count: x.max_occupancy })}`}
                          </span>
                        </span>
                        <span className="text-right">
                          {x.price ? <>
                            <span className="block font-semibold text-slate-800">{money(x.price.total)}</span>
                            <span className="block text-xs text-slate-500">{Number(x.price.tax) > 0 ? t('with tax') : t('in total')}</span>
                          </> : <span className="block max-w-[9rem] text-xs text-amber-800">{t('No price set. Type the agreed price.')}</span>}
                        </span>
                      </label>
                    ))}
                  </div>
                )}
                {type && (
                  <div>
                    <label className={labelClass} htmlFor="walk-room">{t('Room number')}</label>
                    <select id="walk-room" value={roomId} className={inputClass} onChange={(e) => { setRoomId(e.target.value); setDirtyOk(false); }}>
                      {type.rooms.map((r) => <option key={r.id} value={r.id}>{r.clean ? r.room_number : t('{number} (not clean yet)', { number: r.room_number })}</option>)}
                    </select>
                  </div>
                )}
                {room && !room.clean && (
                  <label className={clsx(note, 'flex cursor-pointer items-start gap-2')}>
                    <input type="checkbox" className="mt-0.5" checked={dirtyOk} onChange={(e) => setDirtyOk(e.target.checked)} />
                    <span>{t('This room is not clean yet. The guest may go in all the same.')}</span>
                  </label>
                )}
              </FormSection>
            </div>

            {/* ── price, payment ── */}
            {price && (
              <div className={clsx(card, 'space-y-4')}>
                <div className="space-y-1 text-sm text-slate-600">
                  {new Set(price.nights.map((n) => n.rate)).size === 1 ? (
                    <div className="flex justify-between gap-4">
                      <span>{price.nights.length === 1 ? t('1 night') : t('{count} nights × {amount}', { count: price.nights.length, amount: money(price.nights[0].rate) })}</span>
                      <span>{money(price.subtotal)}</span>
                    </div>
                  ) : price.nights.map((n) => (
                    <div key={n.date} className="flex justify-between gap-4">
                      <span>{showDate(parseLocalDate(n.date))}</span><span>{money(n.rate)}</span>
                    </div>
                  ))}
                  {Number(price.tax) > 0 && <div className="flex justify-between gap-4"><span>{t('Tax')}</span><span>{money(price.tax)}</span></div>}
                  <div className="flex justify-between gap-4 border-t border-slate-200 pt-2 text-lg font-bold text-slate-900">
                    <span>{t('Total')}</span><span>{money(price.total)}</span>
                  </div>
                  {type?.second_currency?.balance && (
                    <p className="text-right text-xs text-slate-500">
                      {t('or {amount} ({rate})', { amount: formatMoney(type.second_currency.balance, type.second_currency.currency), rate: type.second_currency.rate_text })}
                    </p>
                  )}
                </div>
                {mayPay && (
                  <label className="flex cursor-pointer items-center gap-2 text-sm font-medium text-slate-700">
                    <input type="checkbox" checked={pay} onChange={(e) => setPay(e.target.checked)} />
                    {t('The guest pays something now')}
                  </label>
                )}
                {pay && mayPay && options && (
                  <PaymentFields given={options} form={payment} onChange={(patch) => setPayment((p) => ({ ...p, ...patch }))} />
                )}
              </div>
            )}

            {errorBox}
            <button type="submit" disabled={saving || !room || loading} className={clsx(btnPrimary, 'w-full !py-3 !text-base')}>
              {saving ? t('Checking in…') : t('Check the guest in')}
            </button>
            {!room && choices && !loading && <p className="text-center text-sm text-slate-500">{t('Choose a room type first.')}</p>}
          </div>
        </form>
      </PageBody>
    </Layout>
  );
}
