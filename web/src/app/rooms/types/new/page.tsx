'use client';

import { apiErrorMessage } from '@/lib/apiErrors';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { TagIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, FormSection, btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { roomTypeService } from '@/lib/services';
import { t, tCode } from '@/lib/i18n';

const BED_TYPES = ['single', 'double', 'queen', 'king', 'twin', 'suite'];

export default function CreateRoomTypePage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formData, setFormData] = useState({
    name: '',
    code: '',
    description: '',
    base_rate: '',
    max_occupancy: '2',
    bed_type: 'double',
    is_active: true,
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setLoading(true);
      await roomTypeService.create({
        ...formData,
        base_rate: parseFloat(formData.base_rate),
        max_occupancy: parseInt(formData.max_occupancy),
      });
      router.push('/rooms/types');
    } catch (error: any) {
      setError(apiErrorMessage(error, t('Failed to create room type')));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={TagIcon}
          title={t('Create Room Type')}
          subtitle={t('Fill in the details below')}
          crumbs={[{ label: t('Rooms'), href: '/rooms' }, { label: t('Room Types'), href: '/rooms/types' }]}
          actions={<button type="button" onClick={() => router.back()} className={btnSecondary}>{t('Cancel')}</button>}
        />

        {error && (
          <div className="max-w-2xl px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{error}</div>
        )}

        <div className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6">
          <form onSubmit={handleSubmit} className="space-y-5">
            <FormSection title={t('Basic Info')}>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>{t('Name *')}</label>
                  <input
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    placeholder={t('e.g. Deluxe King')}
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>{t('Code *')}</label>
                  <input
                    value={formData.code}
                    onChange={(e) => setFormData({ ...formData, code: e.target.value })}
                    placeholder={t('e.g. DLX-KING')}
                    maxLength={20}
                    required
                    className={inputClass}
                  />
                  <p className="mt-1 text-xs text-gray-500">{t('Short unique identifier (max 20 chars)')}</p>
                </div>
              </div>

              <div>
                <label className={labelClass}>{t('Description')}</label>
                <textarea
                  value={formData.description}
                  onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                  rows={3}
                  placeholder={t('Describe this room type...')}
                  className={`${inputClass} resize-none`}
                />
              </div>
            </FormSection>

            <FormSection title={t('Pricing & Capacity')}>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className={labelClass}>{t('Base Rate (per night) *')}</label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={formData.base_rate}
                    onChange={(e) => setFormData({ ...formData, base_rate: e.target.value })}
                    placeholder="99.00"
                    required
                    className={inputClass}
                  />
                </div>
                <div>
                  <label className={labelClass}>{t('Max Occupancy *')}</label>
                  <input
                    type="number"
                    min="1"
                    max="20"
                    value={formData.max_occupancy}
                    onChange={(e) => setFormData({ ...formData, max_occupancy: e.target.value })}
                    required
                    className={inputClass}
                  />
                </div>
              </div>
            </FormSection>

            <FormSection title={t('Room Features')}>
              <div>
                <label className={labelClass}>{t('Bed Type')}</label>
                <select
                  value={formData.bed_type}
                  onChange={(e) => setFormData({ ...formData, bed_type: e.target.value })}
                  className={inputClass}
                >
                  {BED_TYPES.map((b) => (
                    <option key={b} value={b}>{tCode(b)}</option>
                  ))}
                </select>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  id="is_active"
                  checked={formData.is_active}
                  onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                  className="rounded border-gray-300 text-brand-600 focus:ring-brand-500"
                />
                <label htmlFor="is_active" className="text-sm font-medium text-gray-700">
                  {t('Active (available for booking)')}
                </label>
              </div>
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={() => router.back()} className={btnSecondary}>
                {t('Cancel')}
              </button>
              <button type="submit" disabled={loading} className={btnPrimary}>
                {loading ? t('Creating…') : t('Create Room Type')}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Layout>
  );
}
