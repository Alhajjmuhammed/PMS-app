'use client';

import { useState } from 'react';
import { ConfirmDialog, FormSection, inputClass, labelClass } from '@/components/ui';
import { Notice } from '@/components/payroll/parts';
import { useAuth } from '@/contexts/AuthContext';
import { msg, t, tIn } from '@/lib/i18n';

export const PLACES: { value: string; label: string }[] = [
  { value: 'MAINLAND', label: msg('Tanzania mainland') },
  { value: 'ZANZIBAR', label: msg('Zanzibar') },
  { value: 'OTHER', label: msg('Another country') },
];
export const placeName = (place?: string) => t(PLACES.find((p) => p.value === place)?.label ?? 'Not chosen yet');

/** For the owner of a hotel in Zanzibar: what the law wants and this system does not do (yet). */
export function ZanzibarNotice() {
  return (
    <Notice>
      <p className="font-semibold">{t('Receipts in Zanzibar')}</p>
      <p>{t('Legal Notice 106 of 2026 says that hotels in Zanzibar must use a hotel system that the ZRA has approved and that is connected to its VFMS. This system is not approved by the ZRA and not connected to the VFMS yet. Until it is, issue every receipt in the VFMS yourself, record its number here, and ask the ZRA what your hotel has to do.')}</p>
    </Notice>
  );
}

/**
 * Where the hotel is: it decides what things are called (TRA or ZRA, NSSF or ZSSF) and which
 * taxes and rates are suggested. Nobody's choice is guessed, and it changes nothing that is stored.
 */
export default function HotelPlace({ value, suggestion, saved, isNew, onChange }: {
  value: string;
  /** From the address, while nobody has chosen. */
  suggestion?: string;
  /** What is stored now; the notice for Zanzibar belongs to that. */
  saved?: string;
  isNew?: boolean;
  onChange: (place: string) => void;
}) {
  const { user, isSystemAdmin } = useAuth();
  const [asking, setAsking] = useState('');
  const may = isSystemAdmin || !!user?.is_property_admin;

  return (
    <FormSection title={t('Where is this hotel?')}>
      {!isNew && !value && (
        <Notice>
          {suggestion ? t('Nobody has chosen this yet. From the address it looks like: {place}.', { place: placeName(suggestion) })
            : t('Nobody has chosen this yet.')}{' '}
          {t('Until then everything works and is called as on the Tanzanian mainland.')}
        </Notice>
      )}
      <div>
        <label className={labelClass} htmlFor="hotel-place">{t('Place')}{isNew && ' *'}</label>
        <select id="hotel-place" value={value} required={isNew} disabled={!may} className={inputClass}
          onChange={(e) => (isNew ? onChange(e.target.value) : setAsking(e.target.value))}>
          {!value && <option value="">{t('Choose…')}</option>}
          {PLACES.map((p) => <option key={p.value} value={p.value}>{t(p.label)}</option>)}
        </select>
        <p className="mt-1 text-xs text-gray-500">
          {may ? t('It decides the names on receipts and payslips (TRA or ZRA, NSSF or ZSSF), and which taxes and payroll rates are suggested.')
            : t('Only the owner or the system administrator can choose this.')}
        </p>
      </div>
      {saved === 'ZANZIBAR' && may && <ZanzibarNotice />}
      <ConfirmDialog open={!!asking} danger={false} title={placeName(asking)} confirmLabel={t('Yes, it is there')}
        message={(
          <div className="space-y-2">
            <p>{t('Bills, invoices, receipts and approved payslips stay exactly as they are, with the names they have.')}</p>
            {(value || 'MAINLAND') === asking ? <p>{t('It already works that way, so nothing else changes.')}</p>
              : <p>{t('No tax and no rate is changed by itself. Afterwards look at the taxes on this page and at the payroll rates: the rates have to be entered and confirmed for the new place before the next pay run.')}</p>}
            <p>{t('Then press Save.')}</p>
          </div>
        )}
        onConfirm={() => { onChange(asking); setAsking(''); }} onCancel={() => setAsking('')} />
    </FormSection>
  );
}

/** TIN, VRN and, in Zanzibar, any other number the ZRA gave the hotel. */
export function TaxNumbers({ place, field }: {
  place: string;
  field: (key: 'tax_id' | 'vrn' | 'zra_number') => React.InputHTMLAttributes<HTMLInputElement>;
}) {
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className={labelClass}>{tIn(place, 'TIN')}</label>
          <input {...field('tax_id')} maxLength={50} placeholder={t('Taxpayer number')} className={inputClass} />
        </div>
        <div>
          <label className={labelClass}>{tIn(place, 'VRN')}</label>
          <input {...field('vrn')} maxLength={50} placeholder={t('VAT registration number')} className={inputClass} />
        </div>
      </div>
      {place === 'ZANZIBAR' && (
        <div>
          <label className={labelClass} htmlFor="zra-number">{t('Another ZRA number (optional)')}</label>
          <input {...field('zra_number')} id="zra-number" maxLength={50} className={inputClass} />
          <p className="mt-1 text-xs text-gray-500">{t('Only if the ZRA gave the hotel one besides the two above. It is printed on the bills.')}</p>
        </div>
      )}
    </>
  );
}
