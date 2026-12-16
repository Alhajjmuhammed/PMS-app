'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Layout from '@/components/Layout';
import RoomMovePanel from '@/components/RoomMovePanel';
import { formatMoney } from '@/lib/format';
import clsx from 'clsx';
import { ArrowsRightLeftIcon, HomeModernIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, LoadingState, EmptyState, FormSection, DetailSection, ConfirmDialog, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { roomService, roomTypeService, floorService } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { t, msg } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

const STATUS_OPTIONS = [
  { value: 'VC', label: msg('Vacant Clean') },
  { value: 'VD', label: msg('Vacant Dirty') },
  { value: 'OC', label: msg('Occupied Clean') },
  { value: 'OD', label: msg('Occupied Dirty') },
  { value: 'OOO', label: msg('Out of Order') },
  { value: 'OOS', label: msg('Out of Service') },
];

const STATUS_COLORS: Record<string, string> = {
  VC: 'bg-emerald-100 text-emerald-700',
  VD: 'bg-amber-100 text-amber-700',
  OC: 'bg-blue-100 text-blue-700',
  OD: 'bg-orange-100 text-orange-700',
  OOO: 'bg-red-100 text-red-700',
  OOS: 'bg-slate-100 text-slate-600',
};

export default function RoomDetailPage() {
  const params = useParams();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { can } = usePermissions();
  const canEdit = can('rooms.edit');
  const canDelete = can('rooms.delete');
  const canStatus = can('rooms.status');
  const [room, setRoom] = useState<any>(null);
  const [roomTypes, setRoomTypes] = useState<any[]>([]);
  const [floors, setFloors] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [statusUpdating, setStatusUpdating] = useState(false);
  const [formData, setFormData] = useState<any>({});
  const [pageError, setPageError] = useState<string | null>(null);
  const [moving, setMoving] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    if (params.id) {
      Promise.all([loadRoom(), loadRoomTypes(), loadFloors()]);
    }
  }, [params.id]);

  useEffect(() => {
    if (searchParams.get('edit') === '1' && canEdit) {
      setEditing(true);
    }
  }, [searchParams, canEdit]);

  const loadRoom = async () => {
    try {
      const data = await roomService.getById(parseInt(params.id as string));
      setRoom(data);
      setFormData({
        room_number: data.room_number,
        room_type: data.room_type || '',
        floor: data.floor || '',
        status: data.status,
        notes: data.notes || '',
      });
    } catch (err) {
      setPageError(t('Failed to load room details: {error}', { error: apiErrorMessage(err) }));
    } finally {
      setLoading(false);
    }
  };

  const loadRoomTypes = async () => {
    try {
      const data = await roomTypeService.getAll();
      setRoomTypes(data.results || data);
    } catch {
      // non-critical
    }
  };

  const loadFloors = async () => {
    try {
      const data = await floorService.getAll();
      setFloors(data.results || data);
    } catch {
      // non-critical
    }
  };

  const handleSave = async () => {
    if (!formData.room_number.trim()) {
      setSaveError(t('Room number is required'));
      return;
    }
    try {
      setSaving(true);
      const payload: any = {
        room_number: formData.room_number,
        status: formData.status,
        notes: formData.notes,
      };
      if (formData.room_type) {
        payload.room_type = parseInt(formData.room_type);
      }
      if (formData.floor) {
        payload.floor = parseInt(formData.floor);
      } else {
        payload.floor = null;
      }
      // status is changed through the room-status endpoint (logged), not the edit
      const { status: newStatus, ...fields } = payload;
      const roomId = parseInt(params.id as string);
      let updated = await roomService.update(roomId, fields);
      if (canStatus && newStatus && room && room.status !== newStatus) {
        await roomService.updateStatus(roomId, newStatus);
        updated = { ...updated, status: newStatus };
      }
      setRoom(updated);
      setEditing(false);
    } catch (error: any) {
      setSaveError(apiErrorMessage(error, t('Failed to save changes')));
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (newStatus: string) => {
    if (statusUpdating || room.status === newStatus) return;
    try {
      setStatusUpdating(true);
      await roomService.updateStatus(parseInt(params.id as string), newStatus);
      setRoom({ ...room, status: newStatus });
    } catch (error: any) {
      setSaveError(apiErrorMessage(error, t('Failed to update status')));
    } finally {
      setStatusUpdating(false);
    }
  };

  const handleDelete = async () => {
    try {
      setDeleting(true);
      await roomService.delete(parseInt(params.id as string));
      router.push('/rooms');
    } catch (err) {
      setConfirmDelete(false);
      setSaveError(apiErrorMessage(err, t('Failed to delete room. Please try again.')));
      setDeleting(false);
    }
  };

  const cancelEdit = () => {
    setEditing(false);
    setFormData({
      room_number: room.room_number,
      room_type: room.room_type || '',
      floor: room.floor || '',
      status: room.status,
      notes: room.notes || '',
    });
  };

  const crumbs = [{ label: t('Rooms'), href: '/rooms' }];

  if (loading) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={HomeModernIcon} title={t('Room')} crumbs={crumbs} />
          <LoadingState />
        </div>
      </Layout>
    );
  }

  if (!room) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={HomeModernIcon} title={t('Room')} crumbs={crumbs} />
          <EmptyState
            icon={HomeModernIcon}
            title={t('Room not found.')}
            action={<button onClick={() => router.push('/rooms')} className={btnPrimary}>{t('Back to Rooms')}</button>}
          />
        </div>
      </Layout>
    );
  }

  const statusInfo = STATUS_OPTIONS.find((s) => s.value === room.status);

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={HomeModernIcon}
          title={t('Room {room_number}', { room_number: room.room_number })}
          subtitle={room.room_type_detail?.name || room.room_type_name || t('No room type')}
          crumbs={crumbs}
          actions={!editing ? (
            <>
              <button onClick={() => router.push('/rooms')} className={btnSecondary}>{t('Back to Rooms')}</button>
              {can('frontdesk.room_move') && ['OC', 'OD'].includes(room.status) && (
                <button onClick={() => setMoving(true)} className={btnSecondary}>
                  <ArrowsRightLeftIcon className="w-4 h-4" />{' '}{t('Move guest')}
                </button>
              )}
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

        {pageError && (
          <div className="px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{pageError}</div>
        )}
        {saveError && (
          <div className="px-4 py-3 rounded-xl bg-red-50 text-red-800 border border-red-200 text-sm font-medium">{saveError}</div>
        )}

        {/* ── Quick Status Switcher (view mode only) ── */}
        {!editing && canStatus && (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">{t('Quick Status Update')}</p>
            <div className="flex gap-2 flex-wrap">
              {STATUS_OPTIONS.map((s) => (
                <button
                  key={s.value}
                  onClick={() => handleStatusChange(s.value)}
                  disabled={statusUpdating}
                  className={clsx(
                    'px-3.5 py-1.5 text-xs font-semibold rounded-full border transition-colors disabled:opacity-50',
                    room.status === s.value
                      ? clsx(STATUS_COLORS[s.value], 'border-current')
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                  )}
                >
                  <span className="font-bold">{s.value}</span>
                  <span className="hidden sm:inline"> — {t(s.label)}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── View / Edit Content ── */}
        {!editing ? (

          /* ── VIEW MODE ── */
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-lg bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center text-white font-bold text-sm flex-shrink-0">
                  {room.room_number}
                </div>
                <span className={clsx('text-xs font-semibold px-2.5 py-0.5 rounded-full', STATUS_COLORS[room.status] || 'bg-slate-100 text-slate-600')}>
                  {t(statusInfo?.label || room.status)}
                </span>
              </div>
              <DetailSection title={t('Room Information')} rows={[
                [t('Room Number'), room.room_number],
                [t('Room Type'), room.room_type_detail?.name || room.room_type_name || '—'],
                [t('Floor'), room.floor_name || '—'],
                [t('Building'), room.building_name || '—'],
                [t('Status'), t(statusInfo?.label || room.status)],
              ]} />
              {room.notes && (
                <section>
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{t('Notes')}</p>
                  <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3">{room.notes}</p>
                </section>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
              <p className="text-2xl font-bold text-brand-600">
                {room.room_type_detail?.base_rate != null
                  ? formatMoney(room.room_type_detail.base_rate)
                  : '—'}
                <span className="text-sm text-slate-500 font-normal">{t('/ night')}</span>
              </p>
              <DetailSection title={t('Pricing & Capacity')} rows={[
                [t('Base Rate'), room.room_type_detail?.base_rate != null
                  ? t('{amount} / night', { amount: formatMoney(room.room_type_detail.base_rate) })
                  : '—'],
                [t('Max Occupancy'), room.room_type_detail?.max_occupancy
                  ? t('{max_occupancy} guests', { max_occupancy: room.room_type_detail.max_occupancy })
                  : '—'],
                [t('Bed Type'), room.room_type_detail?.bed_type || '—'],
              ]} />
            </div>
          </div>

        ) : (

          /* ── EDIT MODE ── */
          <div data-unsaved className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-5">
            <FormSection title={t('Room Details')}>
              <div>
                <label className={labelClass}>{t('Room Number *')}</label>
                <input
                  value={formData.room_number}
                  onChange={(e) => setFormData({ ...formData, room_number: e.target.value })}
                  required
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>{t('Room Type')}</label>
                <select
                  value={formData.room_type}
                  onChange={(e) => setFormData({ ...formData, room_type: e.target.value })}
                  className={inputClass}
                >
                  <option value="">{t('— No type assigned —')}</option>
                  {roomTypes.map((rt) => (
                    <option key={rt.id} value={rt.id}>
                      {t('{name} — {amount}/night · {max_occupancy} guests', { name: rt.name, amount: formatMoney(rt.base_rate), max_occupancy: rt.max_occupancy })}
                    </option>
                  ))}
                </select>
              </div>
            </FormSection>

            <FormSection title={t('Location & Status')}>
              <div>
                <label className={labelClass}>
                  {t('Floor')}{' '}<span className="text-gray-400 font-normal">{t('(optional)')}</span>
                </label>
                <select
                  value={formData.floor}
                  onChange={(e) => setFormData({ ...formData, floor: e.target.value })}
                  className={inputClass}
                >
                  <option value="">{t('— No floor assigned —')}</option>
                  {floors.map((f) => (
                    <option key={f.id} value={f.id}>
                      {t('Floor {number}', { number: f.number })}{f.name ? ` — ${f.name}` : ''}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className={labelClass}>{t('Status')}</label>
                <select
                  value={formData.status}
                  disabled={!canStatus}
                  onChange={(e) => setFormData({ ...formData, status: e.target.value })}
                  className={inputClass}
                >
                  {STATUS_OPTIONS.map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.value} — {t(s.label)}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className={labelClass}>{t('Notes')}</label>
                <textarea
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                  rows={3}
                  className={`${inputClass} resize-none`}
                  placeholder={t('Optional notes about this room...')}
                />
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

      <Toast toast={toast} />
      {moving && (
        <RoomMovePanel of={{ room: room.id }} onClose={() => setMoving(false)}
          onMoved={(text) => { setMoving(false); setToast({ msg: text, ok: true }); loadRoom(); }} />
      )}
      <ConfirmDialog
        open={confirmDelete}
        title={t('Delete Room')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <span className="font-semibold text-slate-700">{t('Room {room_number}', { room_number: room.room_number })}</span> })}
        busy={deleting}
        onConfirm={handleDelete}
        onCancel={() => setConfirmDelete(false)}
      />
    </Layout>
  );
}
