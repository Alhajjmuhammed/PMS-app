'use client';

import { useState, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { usePermissions } from '@/contexts/AuthContext';
import { DocumentPlusIcon, ArrowLeftIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, FormSection, Toast, btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { msg, t } from '@/lib/i18n';
import { parseLocalDate, showDate } from '@/lib/dates';

interface Guest {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
}

interface Reservation {
  id: number;
  confirmation_number: string;
  check_in_date: string;
  check_out_date: string;
  status: string;
  rooms: { room_number: string | null }[];
  assigned_room_number?: string | null;
}

const FOLIO_TYPES = [
  { value: 'GUEST', label: msg('Guest') },
  { value: 'MASTER', label: msg('Master') },
  { value: 'GROUP', label: msg('Group') },
  { value: 'COMPANY', label: msg('Company') },
];

export default function NewFolioPage() {
  const router = useRouter();
  const { can } = usePermissions();
  const canPickGuest = can('guests.view');
  const canSeeReservations = can('reservations.view');
  const [resError, setResError] = useState('');
  const [guests, setGuests] = useState<Guest[]>([]);
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [loadingRes, setLoadingRes] = useState(false);
  const [loading, setLoading] = useState(false);
  // Stays true after success so the form cannot create a second folio during
  // the delayed redirect.
  const [submitted, setSubmitted] = useState(false);
  const submittingRef = useRef(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [form, setForm] = useState({
    folio_type: 'GUEST',
    guest: '',
    reservation: '',
    billing_address: '',
    notes: '',
  });

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    if (!canPickGuest) return;
    api.get('/api/v1/guests/')
      .then(r => setGuests(r.data.results ?? r.data))
      .catch((err) => showToast(apiErrorMessage(err, t('Failed to load guests')), false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleGuestChange = async (guestId: string) => {
    setForm(f => ({ ...f, guest: guestId, reservation: '' }));
    setReservations([]);
    setResError('');
    if (!guestId || !canSeeReservations) return;
    setLoadingRes(true);
    try {
      const resp = await api.get(`/api/v1/reservations/?guest=${guestId}&page_size=50`);
      const items: Reservation[] = resp.data.results ?? resp.data;
      setReservations(items);
    } catch (err) {
      // the reservation is optional, but say why the list is empty
      setResError(apiErrorMessage(err, t("Could not load the guest's reservations.")));
    } finally {
      setLoadingRes(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.guest) { showToast(t('Select a guest'), false); return; }
    if (submittingRef.current || submitted) return;
    submittingRef.current = true;
    setLoading(true);
    try {
      const body: any = {
        folio_type: form.folio_type,
        guest: parseInt(form.guest),
        billing_address: form.billing_address || '',
        notes: form.notes || '',
      };
      if (form.reservation) body.reservation = parseInt(form.reservation);
      const resp = await api.post('/api/v1/billing/folios/', body);
      setSubmitted(true);
      showToast(t('Folio created'));
      setTimeout(() => router.push(`/billing/${resp.data.id}`), 1000);
    } catch (e: any) {
      submittingRef.current = false;
      showToast(apiErrorMessage(e, t('Failed to create folio')), false);
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        <Toast toast={toast} />

        <PageHeader
          icon={DocumentPlusIcon}
          title={t('New Folio')}
          subtitle={t('Create a guest billing folio')}
          crumbs={[{ label: t('Billing'), href: '/billing' }]}
          actions={
            <button onClick={() => router.back()} className={btnSecondary}>
              <ArrowLeftIcon className="w-4 h-4" /> {t('Back')}
            </button>
          }
        />

        {!canPickGuest && (
          <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 max-w-2xl">
            {t('Creating a folio needs a guest, and your account may not see guests (permission "View guests"). Ask your manager for it.')}
          </p>
        )}

        <form onSubmit={handleSubmit} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-6 max-w-2xl">

          <FormSection title={t('Folio Details')}>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className={labelClass}>{t('Guest *')}</label>
                <select value={form.guest} required
                  onChange={e => handleGuestChange(e.target.value)}
                  className={inputClass}>
                  <option value="">{t('Select a guest...')}</option>
                  {guests.map(g => (
                    <option key={g.id} value={g.id}>
                      {g.first_name} {g.last_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className={labelClass}>{t('Folio Type')}</label>
                <select value={form.folio_type}
                  onChange={e => setForm(f => ({ ...f, folio_type: e.target.value }))}
                  className={inputClass}>
                  {FOLIO_TYPES.map(type => <option key={type.value} value={type.value}>{t(type.label)}</option>)}
                </select>
              </div>
            </div>

            {resError && <p className="text-sm text-red-600">{resError}</p>}

            {form.guest && canSeeReservations && (
              <div>
                <label className={labelClass}>
                  {t('Link to Reservation')}
                  <span className="text-gray-400 font-normal ml-1">{t('(optional — links room number)')}</span>
                </label>
                <select value={form.reservation}
                  onChange={e => setForm(f => ({ ...f, reservation: e.target.value }))}
                  disabled={loadingRes}
                  className={`${inputClass} disabled:opacity-50`}>
                  <option value="">{loadingRes ? t('Loading reservations…') : reservations.length === 0 ? t('No open reservations') : t('No reservation (standalone folio)')}</option>
                  {reservations.map(r => (
                    <option key={r.id} value={r.id}>
                      {r.confirmation_number} · {showDate(parseLocalDate(r.check_in_date))} → {showDate(parseLocalDate(r.check_out_date))}
                      {(r.assigned_room_number ?? r.rooms?.[0]?.room_number) ? ` · ${t('Room {number}', { number: r.assigned_room_number ?? r.rooms[0].room_number })}` : ''}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </FormSection>

          <FormSection title={t('Billing Info')}>
            <div>
              <label className={labelClass}>{t('Billing Address')}</label>
              <input value={form.billing_address}
                onChange={e => setForm(f => ({ ...f, billing_address: e.target.value }))}
                placeholder={t('Optional billing address')}
                className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('Notes')}</label>
              <textarea rows={3} value={form.notes}
                onChange={e => setForm(f => ({ ...f, notes: e.target.value }))}
                placeholder={t('Internal notes...')}
                className={`${inputClass} resize-none`} />
            </div>
          </FormSection>

          <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
            <button type="button" onClick={() => router.back()} className={btnSecondary}>
              {t('Cancel')}
            </button>
            <button type="submit" disabled={loading || submitted} className={btnPrimary}>
              {loading ? t('Creating...') : submitted ? t('Folio created') : t('Create Folio')}
            </button>
          </div>

        </form>

      </div>
    </Layout>
  );
}
