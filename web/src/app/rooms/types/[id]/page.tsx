'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { moneyOrDash } from '@/lib/format';
import { TagIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, LoadingState, FormSection, DetailSection, ConfirmDialog,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { roomTypeService } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t, tCode } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

const BED_TYPES = ['single', 'double', 'queen', 'king', 'twin', 'suite'];

export default function RoomTypeDetailPage() {
  const params = useParams();
  const router = useRouter();
  const { can } = usePermissions();
  const canEdit = can('rooms.edit');
  const canDelete = can('rooms.delete');
  const [roomType, setRoomType] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [formData, setFormData] = useState<any>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (params.id) loadRoomType();
  }, [params.id]);

  const loadRoomType = async () => {
    try {
      const data = await roomTypeService.getById(parseInt(params.id as string));
      setRoomType(data);
      setFormData({
        name: data.name,
        code: data.code,
        description: data.description || '',
        base_rate: data.base_rate,
        max_occupancy: data.max_occupancy,
        bed_type: data.bed_type || 'double',
        is_active: data.is_active ?? true,
      });
    } catch (err) {
      setError(t('Failed to load room type: {error}', { error: apiErrorMessage(err) }));
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async () => {
    try {
      setSaving(true);
      const updated = await roomTypeService.update(parseInt(params.id as string), {
        ...formData,
        base_rate: parseFloat(formData.base_rate),
        max_occupancy: parseInt(formData.max_occupancy),
      });
      setRoomType(updated);
      setEditing(false);
    } catch (error: any) {
      setError(apiErrorMessage(error, t('Failed to save changes')));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    try {
      setDeleting(true);
      await roomTypeService.delete(parseInt(params.id as string));
      router.push('/rooms/types');
    } catch (err) {
      setConfirmDelete(false);
      setError(apiErrorMessage(err, t('Failed to delete room type. Please try again.')));
      setDeleting(false);
    }
  };

  const cancelEdit = () => {
    setEditing(false);
    setFormData({
      name: roomType.name,
      code: roomType.code,
      description: roomType.description || '',
      base_rate: roomType.base_rate,
      max_occupancy: roomType.max_occupancy,
      bed_type: roomType.bed_type || 'double',
      is_active: roomType.is_active ?? true,
    });
  };

  const crumbs = [{ label: t('Rooms'), href: '/rooms' }, { label: t('Room Types'), href: '/rooms/types' }];

  if (loading) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={TagIcon} title={t('Room Type')} crumbs={crumbs} />
          <LoadingState />
        </div>
      </Layout>
    );
  }

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={TagIcon}
          title={roomType?.name ?? t('Room Type')}
          subtitle={t('Room Type #{id}', { id: roomType?.id ?? '' })}
          crumbs={crumbs}
          actions={!editing ? (
            <>
              <button onClick={() => router.back()} className={btnSecondary}>{t('Back')}</button>
              {canEdit && (
                <button onClick={() => setEditing(true)} className={btnSecondary}>
                  <PencilSquareIcon className="w-4 h-4" />{' '}{t('Edit')}
                </button>
              )}
              {canDelete && (
                <button onClick={() => setConfirmDelete(true)} disabled={deleting}
                  className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-white bg-red-600 hover:bg-red-700 transition-colors shadow-sm disabled:opacity-60">
                  <TrashIcon className="w-4 h-4" /> {deleting ? t('Deleting…') : t('Delete')}
                </button>
              )}
            </>
          ) : (
            <>
              <button onClick={cancelEdit} className={btnSecondary}>{t('Cancel')}</button>
              <button onClick={handleSave} disabled={saving} className={btnPrimary}>
                {saving ? t('Saving…') : t('Save Changes')}
              </button>
            </>
          )}
        />

        {error && (
          <div className="max-w-2xl px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{error}</div>
        )}

        {!editing ? (
          /* ── View Mode ── */
          <div className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-5">
            <div className="flex items-center justify-between gap-4 flex-wrap">
              <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full ${roomType?.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>
                {roomType?.is_active ? t('ACTIVE') : t('INACTIVE')}
              </span>
              <p className="text-2xl font-bold text-brand-600">
                {moneyOrDash(roomType?.base_rate)}
                <span className="text-sm text-slate-500 font-normal">{t('/ night')}</span>
              </p>
            </div>

            <DetailSection title={t('Room Type Details')} rows={[
              [t('Name'), roomType?.name],
              [t('Code'), roomType?.code],
              [t('Base Rate'), t('{amount} / night', { amount: moneyOrDash(roomType?.base_rate) })],
              [t('Max Occupancy'), t('{max_occupancy} guests', { max_occupancy: roomType?.max_occupancy })],
              [t('Bed Type'), <span key="bed" className="capitalize">{roomType?.bed_type}</span>],
            ]} />

            {roomType?.description && (
              <section>
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Description')}</p>
                <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3">{roomType.description}</p>
              </section>
            )}

            {roomType?.amenities?.length > 0 && (
              <section>
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Amenities')}</p>
                <div className="flex flex-wrap gap-2">
                  {roomType.amenities.map((amenity: string, idx: number) => (
                    <span key={idx} className="px-3 py-1 bg-brand-50 text-brand-700 rounded-full text-xs font-medium">
                      {amenity}
                    </span>
                  ))}
                </div>
              </section>
            )}
          </div>
        ) : (
          /* ── Edit Mode ── */
          <div data-unsaved className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-5">
            <FormSection title={t('Basic Info')}>
              <div>
                <label className={labelClass}>{t('Name *')}</label>
                <input
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  required
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>{t('Code *')}</label>
                <input
                  value={formData.code}
                  onChange={(e) => setFormData({ ...formData, code: e.target.value })}
                  maxLength={20}
                  required
                  className={inputClass}
                />
                <p className="mt-1 text-xs text-gray-500">{t('Short unique identifier (max 20 chars)')}</p>
              </div>

              <div>
                <label className={labelClass}>{t('Description')}</label>
                <textarea
                  value={formData.description}
                  onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                  rows={3}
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
                  id="is_active_edit"
                  checked={formData.is_active}
                  onChange={(e) => setFormData({ ...formData, is_active: e.target.checked })}
                  className="rounded border-gray-300 text-brand-600 focus:ring-brand-500"
                />
                <label htmlFor="is_active_edit" className="text-sm font-medium text-gray-700">
                  {t('Active (available for booking)')}
                </label>
              </div>
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={cancelEdit} className={btnSecondary}>{t('Cancel')}</button>
              <button type="button" onClick={handleSave} disabled={saving} className={btnPrimary}>
                {saving ? t('Saving…') : t('Save Changes')}
              </button>
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmDelete}
        title={t('Delete Room Type')}
        message={tNodes('Delete the room type {name}? Rooms using this type will be affected.', { name: <span className="font-semibold text-slate-700">&ldquo;{roomType?.name}&rdquo;</span> })}
        busy={deleting}
        onConfirm={handleDelete}
        onCancel={() => setConfirmDelete(false)}
      />
    </Layout>
  );
}
