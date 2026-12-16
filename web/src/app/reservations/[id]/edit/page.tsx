'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { PencilSquareIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, LoadingState, FormSection, btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import api from '@/lib/api';
import { reservationService } from '@/lib/services';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t } from '@/lib/i18n';

export default function EditReservationPage() {
  const params = useParams();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  // Guest and room are shown read-only: PATCH /reservations/<id>/ ignores
  // guest/room changes (guest and rooms are read-only in ReservationSerializer).
  const [guestLabel, setGuestLabel] = useState('');
  const [roomLabel, setRoomLabel] = useState('');
  // A guest who is in the house, at a hotel with a tax per person: the nights already on the bill
  const [inHouse, setInHouse] = useState<{ adults: number; children: number } | null>(null);
  const [sinceArrival, setSinceArrival] = useState(false);
  const [formData, setFormData] = useState({
    check_in_date: '',
    check_out_date: '',
    adults: 1,
    children: 0,
    special_requests: '',
  });

  useEffect(() => {
    if (params.id) {
      loadReservation();
    }
  }, [params.id]);

  const loadReservation = async () => {
    try {
      const data = await reservationService.getById(parseInt(params.id as string));
      const guestName = [data.guest?.first_name, data.guest?.last_name].filter(Boolean).join(' ');
      setGuestLabel(guestName || (data.guest?.id ? t('Guest no. {id}', { id: data.guest.id }) : '—'));
      // The API returns rooms[] (ReservationRoom), not a single `room`
      const firstRoom = data.rooms?.[0];
      setRoomLabel(
        data.assigned_room_number ||
        firstRoom?.room_number ||
        (firstRoom?.room_type_name ? t('{type} (no room yet)', { type: firstRoom.room_type_name }) : '') ||
        '—',
      );
      setFormData({
        check_in_date: data.check_in_date,
        check_out_date: data.check_out_date,
        adults: data.adults || 1,
        children: data.children || 0,
        special_requests: data.special_requests || '',
      });
      if (data.status === 'CHECKED_IN') {
        const { data: taxes } = await api.get<any>('/api/v1/properties/taxes/active/').catch(() => ({ data: [] }));
        const list = Array.isArray(taxes) ? taxes : taxes.results ?? [];
        if (list.some((x: { per_person?: boolean }) => x.per_person)) setInHouse({ adults: data.adults || 1, children: data.children || 0 });
      }
    } catch (error) {
      setMessage({ text: apiErrorMessage(error, t('Failed to load reservation.')), ok: false });
    } finally {
      setLoading(false);
    }
  };

  const guestsChanged = !!inHouse && (formData.adults !== inHouse.adults || (formData.children || 0) !== inHouse.children);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    try {
      setLoading(true);
      // Only fields the reservation serializer accepts for update
      await reservationService.update(parseInt(params.id as string), {
        check_in_date: formData.check_in_date,
        check_out_date: formData.check_out_date,
        adults: formData.adults,
        children: formData.children || 0,   // the emptied field is NaN
        special_requests: formData.special_requests,
        ...(guestsChanged && sinceArrival && { guests_since: 'arrival' }),
      });
      setMessage({ text: t('Reservation updated successfully!'), ok: true });
      // /reservations/<id> only redirects to the list, so go there directly
      setTimeout(() => router.push('/reservations'), 1000);
    } catch (error: any) {
      setMessage({ text: apiErrorMessage(error, t('Failed to update reservation.')), ok: false });
    } finally {
      setLoading(false);
    }
  };

  const header = (
    <PageHeader
      icon={PencilSquareIcon}
      title={t('Edit Reservation')}
      subtitle={t('Update the reservation details')}
      crumbs={[{ label: t('Reservations'), href: '/reservations' }]}
      actions={<button type="button" onClick={() => router.back()} className={btnSecondary}>{t('Cancel')}</button>}
    />
  );

  if (loading) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          {header}
          <LoadingState />
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        {header}
        {message && (
          <div className={`max-w-2xl px-4 py-3 rounded-xl text-sm font-medium border ${message.ok ? 'bg-emerald-50 text-emerald-800 border-emerald-200' : 'bg-red-50 text-red-800 border-red-200'}`}>{message.text}</div>
        )}

        <div className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <form onSubmit={handleSubmit} className="space-y-5">
            <FormSection title={t('Guest & Room')}>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>{t('Guest')}</label>
                  <input type="text" value={guestLabel} readOnly disabled className={inputClass} />
                </div>
                <div>
                  <label className={labelClass}>{t('Room')}</label>
                  <input type="text" value={roomLabel} readOnly disabled className={inputClass} />
                </div>
              </div>
              <p className="text-xs text-slate-500">
                {t('Guest and room cannot be changed here. Room assignment happens at check-in.')}
              </p>
            </FormSection>

            <FormSection title={t('Stay Dates')}>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>{t('Check-in Date *')}</label>
                  <input
                    type="date"
                    value={formData.check_in_date}
                    onChange={(e) => setFormData({ ...formData, check_in_date: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>{t('Check-out Date *')}</label>
                  <input
                    type="date"
                    value={formData.check_out_date}
                    onChange={(e) => setFormData({ ...formData, check_out_date: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
              </div>
            </FormSection>

            <FormSection title={t('Occupancy')}>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>{t('Adults *')}</label>
                  <input
                    type="number"
                    min="1"
                    value={formData.adults}
                    onChange={(e) => setFormData({ ...formData, adults: parseInt(e.target.value) })}
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>{t('Children')}</label>
                  <input
                    type="number"
                    min="0"
                    value={formData.children}
                    onChange={(e) => setFormData({ ...formData, children: parseInt(e.target.value) })}
                    className={inputClass}
                  />
                </div>
              </div>
              {guestsChanged && (
                <label className="flex items-start gap-3 text-sm text-gray-700">
                  <input type="checkbox" checked={sinceArrival} onChange={(e) => setSinceArrival(e.target.checked)} className="mt-0.5 h-4 w-4 rounded border-gray-300" />
                  <span>
                    {t('This number was right since the arrival')}
                    <span className="block text-xs text-slate-500">{t('The tax per person changes from tonight on. Tick this to put the nights before right as well.')}</span>
                  </span>
                </label>
              )}
            </FormSection>

            <FormSection title={t('Notes')}>
              <div>
                <label className={labelClass}>{t('Special Requests')}</label>
                <textarea
                  value={formData.special_requests}
                  onChange={(e) => setFormData({ ...formData, special_requests: e.target.value })}
                  rows={4}
                  className={`${inputClass} resize-none`}
                />
              </div>
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={() => router.back()} className={btnSecondary}>
                {t('Cancel')}
              </button>
              <button type="submit" disabled={loading} className={btnPrimary}>
                {loading ? t('Saving…') : t('Update Reservation')}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Layout>
  );
}
