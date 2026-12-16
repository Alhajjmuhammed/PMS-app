'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { PencilSquareIcon, PlusIcon } from '@heroicons/react/24/outline';
import { FormPanel, FormSpec, Notice, Values } from '@/components/payroll/parts';
import { FormSection, btnSecondary } from '@/components/ui';
import { useAuth } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { currencyChoices, formatMoney, usualSecondCurrency } from '@/lib/format';
import { msg, t } from '@/lib/i18n';

interface Tax {
  id?: number; name: string; code: string; rate: string; is_percentage: boolean; applies_to_room: boolean;
  applies_to_services: boolean; is_active?: boolean; kind: string; per_person: boolean; count_children?: boolean;
  currency: string; own_rate?: string | null;
}
interface Advice {
  location: string; star_rating: number;
  suggestions: (Tax & { why: string })[];
  warnings: { text: string; values: Record<string, string> }[];
}

const HOW = [
  { value: 'PERCENT', label: msg('A percentage of the price') },
  { value: 'PERSON', label: msg('An amount for each guest and night') },
  { value: 'CHARGE', label: msg('A fixed amount on each charge') },
];
const EMPTY: Tax = {
  name: '', code: '', rate: '', is_percentage: true, applies_to_room: true, applies_to_services: true, kind: '', per_person: false, currency: '',
};
const bare = (value?: string | null) => (value ? String(Number(value)) : '');

/**
 * The taxes on the hotel's charges. What is usual where the hotel is, is only offered: nothing is
 * charged before somebody adds it. A change counts for new charges; those on a bill keep theirs.
 */
export default function HotelTaxes({ propertyId, currency, canManage }: { propertyId: number; currency: string; canManage: boolean }) {
  const { isSystemAdmin } = useAuth();
  // the system administrator looks at a hotel he has not chosen for the other pages
  const config = useMemo(() => (isSystemAdmin ? { headers: { 'X-Property-Id': String(propertyId) } } : undefined), [isSystemAdmin, propertyId]);
  const [taxes, setTaxes] = useState<Tax[] | null>(null);
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [form, setForm] = useState<FormSpec | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const url = '/api/v1/properties/taxes/';

  const load = useCallback(async () => {
    try {
      const [list, tips] = await Promise.all([api.get<any>(url, config), api.get<Advice>(`${url}advice/`, config)]);
      setTaxes(Array.isArray(list.data) ? list.data : list.data.results ?? []);
      setAdvice(tips.data);
      setError('');
    } catch (err) {
      setError(apiErrorMessage(err, t('The taxes could not be loaded.')));
    }
  }, [config]);
  useEffect(() => { load(); }, [load]);

  const open = (tax: Tax, why?: string) => {
    const percent = (v: Values) => v.how === 'PERCENT';
    const person = (v: Values) => v.how === 'PERSON';
    const foreign = (v: Values) => person(v) && v.currency !== currency;
    setForm({
      title: tax.id ? t('Change tax') : t('Add tax'),
      subtitle: t('For new charges. Charges that are on a bill keep their tax.'),
      intro: why ? <Notice>{t(why)}</Notice> : undefined,
      sections: [{
        title: t('Tax'),
        fields: [
          { name: 'name', label: t('Name on the bill'), required: true, max: 100 },
          { name: 'how', label: t('How it is worked out'), type: 'select', options: HOW.filter((h) => h.value !== 'CHARGE' || (!tax.is_percentage && !tax.per_person)) },
          { name: 'percent', label: t('Percent'), type: 'number', max: 100, required: true, shown: percent },
          { name: 'amount', label: t('Amount for one guest and night'), type: 'number', required: true, shown: person },
          { name: 'fixed', label: t('Amount in {currency}', { currency }), type: 'number', required: true, shown: (v) => v.how === 'CHARGE' },
          { name: 'currency', label: t('Currency of the amount'), type: 'select', shown: person,
            options: Array.from(new Set([currency, usualSecondCurrency(currency), ...currencyChoices(tax.currency || currency)])).map((c) => ({ value: c, label: c })) },
          { name: 'own_rate', label: t('Exchange rate for this tax'), type: 'number', step: '0.000001', shown: foreign,
            hint: t('What one unit is worth in {currency}. Leave it empty to use the exchange rate of the hotel.', { currency }) },
          { name: 'count_children', label: t('Children count too'), type: 'check', shown: person },
          { name: 'applies_to_room', label: t('On rooms'), type: 'check', shown: (v) => !person(v) },
          { name: 'applies_to_services', label: t('On everything else (food, laundry and so on)'), type: 'check', shown: (v) => !person(v) },
        ],
      }],
      initial: {
        name: tax.name, how: tax.per_person ? 'PERSON' : tax.is_percentage ? 'PERCENT' : 'CHARGE',
        percent: bare(tax.rate), amount: bare(tax.rate), fixed: bare(tax.rate), currency: tax.currency || currency,
        own_rate: bare(tax.own_rate), count_children: tax.count_children ?? true, applies_to_room: tax.applies_to_room,
        applies_to_services: tax.applies_to_services,
      },
      save: async (v) => {
        const each = person(v);
        const body = {
          name: v.name, kind: tax.kind, property: propertyId, is_percentage: percent(v), per_person: each,
          rate: percent(v) ? v.percent : each ? v.amount : v.fixed,
          currency: foreign(v) ? v.currency : '', own_rate: (foreign(v) && v.own_rate) || null, count_children: v.count_children,
          applies_to_room: each || v.applies_to_room, applies_to_services: !each && v.applies_to_services,
          ...(!tax.id && { code: tax.code || `${String(v.name).toUpperCase().replace(/[^A-Z0-9]+/g, '_').slice(0, 16)}` }),
        };
        if (tax.id) await api.patch(`${url}${tax.id}/`, body, config);
        else await api.post(url, body, config);
        await load();
      },
    });
  };

  const turn = async (tax: Tax) => {
    setBusy(true);
    try {
      await api.patch(`${url}${tax.id}/`, { is_active: !tax.is_active }, config);
      await load();
    } catch (err) {
      setError(apiErrorMessage(err, t('This could not be saved.')));
    } finally {
      setBusy(false);
    }
  };

  const how = (x: Tax) => {
    if (!x.per_person) {
      const on = x.applies_to_room && x.applies_to_services ? t('on everything') : x.applies_to_room ? t('on rooms') : t('on everything else than rooms');
      return `${x.is_percentage ? `${bare(x.rate)}%` : t('{amount} on each charge', { amount: formatMoney(x.rate, currency) })} · ${on}`;
    }
    return [
      t('{amount} for each guest and night', { amount: formatMoney(x.rate, x.currency || currency) }),
      !x.count_children && t('children do not count'),
      x.own_rate && `1 ${x.currency} = ${Number(x.own_rate).toLocaleString('en-US', { maximumFractionDigits: 6 })} ${currency}`,
    ].filter(Boolean).join(' · ');
  };

  return (
    <FormSection title={t('Taxes')}>
      <p className="text-sm text-slate-600">
        {t('Added on top of the prices, on every new charge. Charges that are on a bill already keep the tax they have.')}
      </p>
      {error && <Notice tone="red">{error}</Notice>}
      {advice?.warnings.map((w) => <Notice key={w.text + w.values.name} tone="red">{t(w.text, w.values)}</Notice>)}
      {taxes?.length === 0 && <p className="text-sm text-slate-500">{t('No tax is charged.')}</p>}
      {!!taxes?.length && (
        <ul className="divide-y divide-slate-100">
          {taxes.map((x) => (
            <li key={x.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <div className="min-w-0 flex-1 basis-48">
                <p className={`break-words font-semibold ${x.is_active ? 'text-slate-800' : 'text-slate-400'}`}>
                  {t(x.name)}{!x.is_active && <span className="ml-2 text-xs font-normal">{t('Switched off')}</span>}
                </p>
                <p className="text-xs text-slate-500">{how(x)}</p>
              </div>
              {canManage && (
                <div className="flex gap-2">
                  <button type="button" disabled={busy} onClick={() => turn(x)} className={btnSecondary}>{x.is_active ? t('Switch off') : t('Switch on')}</button>
                  <button type="button" aria-label={t('Change {name}', { name: t(x.name) })} onClick={() => open(x)} className={btnSecondary}><PencilSquareIcon className="h-4 w-4" /></button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManage && !!advice?.suggestions.length && (
        <div className="space-y-2 rounded-xl bg-slate-50 p-3">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{t('Usual here. Check with your accountant before you add one.')}</p>
          {advice.suggestions.map((s) => (
            <div key={s.kind} className="flex flex-wrap items-start justify-between gap-3 text-sm">
              <div className="min-w-0 flex-1 basis-48">
                <p className="font-semibold text-slate-800">{t(s.name)}{s.rate && ` ${s.rate}%`}</p>
                <p className="text-xs text-slate-500">{t(s.why)}</p>
              </div>
              <button type="button" onClick={() => open(s, s.why)} className={btnSecondary}><PlusIcon className="h-4 w-4" />{' '}{t('Add')}</button>
            </div>
          ))}
        </div>
      )}
      {canManage && taxes && (
        <button type="button" onClick={() => open(EMPTY)} className="text-sm font-semibold text-brand-600">{t('Add another tax')}</button>
      )}
      {form && <FormPanel key={form.title + form.initial.name} spec={form} onClose={() => setForm(null)} />}
    </FormSection>
  );
}
