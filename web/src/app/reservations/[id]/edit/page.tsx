'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { PencilSquareIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, LoadingState, FormSection, btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { reservationService } from '@/lib/services';

export default function EditReservationPage() {
  const params = useParams();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [formData, setFormData] = useState({
    guest_id: '',
    room_id: '',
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
      setFormData({
        guest_id: data.guest?.id || '',
        room_id: data.room?.id || '',
        check_in_date: data.check_in_date,
        check_out_date: data.check_out_date,
        adults: data.adults || 1,
        children: data.children || 0,
        special_requests: data.special_requests || '',
      });
    } catch (error) {
      setMessage({ text: 'Failed to load reservation.', ok: false });
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    
    try {
      setLoading(true);
      await reservationService.update(parseInt(params.id as string), formData);
      setMessage({ text: 'Reservation updated successfully!', ok: true });
      setTimeout(() => router.push(`/reservations/${params.id}`), 1000);
    } catch (error: any) {
      const d = error?.response?.data;
      const reason =
        d?.error ||
        d?.detail ||
        (d && typeof d === 'object'
          ? Object.values(d).flat().filter((v) => typeof v === 'string').join(' ')
          : '');
      setMessage({ text: reason || 'Failed to update reservation.', ok: false });
    } finally {
      setLoading(false);
    }
  };

  const header = (
    <PageHeader
      icon={PencilSquareIcon}
      title="Edit Reservation"
      subtitle="Update the reservation details"
      crumbs={[{ label: 'Reservations', href: '/reservations' }]}
      actions={<button type="button" onClick={() => router.back()} className={btnSecondary}>Cancel</button>}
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
            <FormSection title="Guest & Room">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>Guest ID *</label>
                  <input
                    type="number"
                    value={formData.guest_id}
                    onChange={(e) => setFormData({ ...formData, guest_id: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>Room ID *</label>
                  <input
                    type="number"
                    value={formData.room_id}
                    onChange={(e) => setFormData({ ...formData, room_id: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
              </div>
            </FormSection>

            <FormSection title="Stay Dates">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>Check-in Date *</label>
                  <input
                    type="date"
                    value={formData.check_in_date}
                    onChange={(e) => setFormData({ ...formData, check_in_date: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>Check-out Date *</label>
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

            <FormSection title="Occupancy">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>Adults *</label>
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
                  <label className={labelClass}>Children</label>
                  <input
                    type="number"
                    min="0"
                    value={formData.children}
                    onChange={(e) => setFormData({ ...formData, children: parseInt(e.target.value) })}
                    className={inputClass}
                  />
                </div>
              </div>
            </FormSection>

            <FormSection title="Notes">
              <div>
                <label className={labelClass}>Special Requests</label>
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
                Cancel
              </button>
              <button type="submit" disabled={loading} className={btnPrimary}>
                {loading ? 'Saving…' : 'Update Reservation'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Layout>
  );
}
