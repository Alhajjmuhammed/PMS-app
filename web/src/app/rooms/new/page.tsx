'use client';

import { apiErrorMessage } from '@/lib/apiErrors';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import { HomeModernIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, FormSection, btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { roomService, roomTypeService, floorService } from '@/lib/services';

const STATUS_OPTIONS = [
  { value: 'VC', label: 'Vacant Clean' },
  { value: 'VD', label: 'Vacant Dirty' },
  { value: 'OC', label: 'Occupied Clean' },
  { value: 'OD', label: 'Occupied Dirty' },
  { value: 'OOO', label: 'Out of Order' },
  { value: 'OOS', label: 'Out of Service' },
];

export default function CreateRoomPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [roomTypes, setRoomTypes] = useState<any[]>([]);
  const [floors, setFloors] = useState<any[]>([]);
  const [formData, setFormData] = useState({
    room_number: '',
    room_type: '',
    floor: '',
    status: 'VC',
  });

  useEffect(() => {
    loadRoomTypes();
    loadFloors();
  }, []);

  const loadFloors = async () => {
    try {
      const data = await floorService.getAll();
      setFloors(data.results || data);
    } catch {
      // non-critical
    }
  };

  const loadRoomTypes = async () => {
    try {
      const data = await roomTypeService.getAll();
      setRoomTypes(data.results || data);
    } catch (error) {
      console.error('Failed to load room types:', error);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setLoading(true);
      const payload: any = {
        room_number: formData.room_number,
        room_type: parseInt(formData.room_type),
        status: formData.status,
      };
      if (formData.floor) payload.floor = parseInt(formData.floor);
      await roomService.create(payload);
      router.push('/rooms');
    } catch (error: any) {
      setError(apiErrorMessage(error, 'Failed to create room'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={HomeModernIcon}
          title="Create New Room"
          subtitle="Fill in the details below"
          crumbs={[{ label: 'Rooms', href: '/rooms' }]}
          actions={<button type="button" onClick={() => router.back()} className={btnSecondary}>Cancel</button>}
        />

        {error && (
          <div className="max-w-2xl px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{error}</div>
        )}

        <div className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <form onSubmit={handleSubmit} className="space-y-5">
            <FormSection title="Room Details">
              <div>
                <label className={labelClass}>Room Number *</label>
                <input
                  value={formData.room_number}
                  onChange={(e) => setFormData({ ...formData, room_number: e.target.value })}
                  placeholder="101"
                  required
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>
                  Room Type <span className="text-red-500">*</span>
                </label>
                <select
                  value={formData.room_type}
                  onChange={(e) => setFormData({ ...formData, room_type: e.target.value })}
                  className={inputClass}
                  required
                >
                  <option value="">Select a room type...</option>
                  {roomTypes.map((rt) => (
                    <option key={rt.id} value={rt.id}>
                      {rt.name} — {formatMoney(rt.base_rate)}/night · {rt.max_occupancy} guests
                    </option>
                  ))}
                </select>
                {roomTypes.length === 0 && (
                  <p className="mt-1 text-xs text-amber-600">
                    No room types found.{' '}
                    <a href="/rooms/types/new" className="underline">Create a room type first</a>.
                  </p>
                )}
              </div>
            </FormSection>

            <FormSection title="Location & Status">
              <div>
                <label className={labelClass}>
                  Floor <span className="text-gray-400 font-normal">(optional)</span>
                </label>
                <select
                  value={formData.floor}
                  onChange={(e) => setFormData({ ...formData, floor: e.target.value })}
                  className={inputClass}
                >
                  <option value="">— No floor assigned —</option>
                  {floors.map((f) => (
                    <option key={f.id} value={f.id}>
                      Floor {f.number}{f.name ? ` — ${f.name}` : ''}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className={labelClass}>Status</label>
                <select
                  value={formData.status}
                  onChange={(e) => setFormData({ ...formData, status: e.target.value })}
                  className={inputClass}
                >
                  {STATUS_OPTIONS.map((s) => (
                    <option key={s.value} value={s.value}>{s.label}</option>
                  ))}
                </select>
              </div>
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={() => router.back()} className={btnSecondary}>
                Cancel
              </button>
              <button type="submit" disabled={loading} className={btnPrimary}>
                {loading ? 'Creating…' : 'Create Room'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Layout>
  );
}
