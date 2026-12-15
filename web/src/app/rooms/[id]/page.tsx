'use client';

import { useEffect, useState } from 'react';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import clsx from 'clsx';
import { HomeModernIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, LoadingState, EmptyState, FormSection, DetailSection, ConfirmDialog,
  btnPrimary, btnSecondary, labelClass, inputClass,
} from '@/components/ui';
import { roomService, roomTypeService, floorService } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';

const STATUS_OPTIONS = [
  { value: 'VC', label: 'Vacant Clean' },
  { value: 'VD', label: 'Vacant Dirty' },
  { value: 'OC', label: 'Occupied Clean' },
  { value: 'OD', label: 'Occupied Dirty' },
  { value: 'OOO', label: 'Out of Order' },
  { value: 'OOS', label: 'Out of Service' },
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
      setPageError(`Failed to load room details: ${apiErrorMessage(err)}`);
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
      setSaveError('Room number is required');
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
      setSaveError(apiErrorMessage(error, 'Failed to save changes'));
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
      setSaveError(apiErrorMessage(error, 'Failed to update status'));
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
      setSaveError(apiErrorMessage(err, 'Failed to delete room. Please try again.'));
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

  const crumbs = [{ label: 'Rooms', href: '/rooms' }];

  if (loading) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={HomeModernIcon} title="Room" crumbs={crumbs} />
          <LoadingState />
        </div>
      </Layout>
    );
  }

  if (!room) {
    return (
      <Layout>
        <div className="p-5 lg:p-6 space-y-5">
          <PageHeader icon={HomeModernIcon} title="Room" crumbs={crumbs} />
          <EmptyState
            icon={HomeModernIcon}
            title="Room not found."
            action={<button onClick={() => router.push('/rooms')} className={btnPrimary}>Back to Rooms</button>}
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
          title={`Room ${room.room_number}`}
          subtitle={room.room_type_detail?.name || room.room_type_name || 'No room type'}
          crumbs={crumbs}
          actions={!editing ? (
            <>
              <button onClick={() => router.push('/rooms')} className={btnSecondary}>Back to Rooms</button>
              {canEdit && (
                <button onClick={() => setEditing(true)} className={btnSecondary}>
                  <PencilSquareIcon className="w-4 h-4" /> Edit
                </button>
              )}
              {canDelete && (
                <button onClick={() => setConfirmDelete(true)} disabled={deleting}
                  className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-white bg-red-600 hover:bg-red-700 transition-colors shadow-sm disabled:opacity-60">
                  <TrashIcon className="w-4 h-4" /> {deleting ? 'Deleting…' : 'Delete'}
                </button>
              )}
            </>
          ) : (
            <>
              <button onClick={cancelEdit} className={btnSecondary}>Cancel</button>
              <button onClick={handleSave} disabled={saving} className={btnPrimary}>
                {saving ? 'Saving…' : 'Save Changes'}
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
            <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Quick Status Update</p>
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
                  <span className="hidden sm:inline"> — {s.label}</span>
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
                  {statusInfo?.label || room.status}
                </span>
              </div>
              <DetailSection title="Room Information" rows={[
                ['Room Number', room.room_number],
                ['Room Type', room.room_type_detail?.name || room.room_type_name || 'N/A'],
                ['Floor', room.floor_name || 'N/A'],
                ['Building', room.building_name || 'N/A'],
                ['Status', statusInfo?.label || room.status],
              ]} />
              {room.notes && (
                <section>
                  <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Notes</p>
                  <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3">{room.notes}</p>
                </section>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
              <p className="text-2xl font-bold text-brand-600">
                {room.room_type_detail?.base_rate != null
                  ? formatMoney(room.room_type_detail.base_rate)
                  : '—'}
                <span className="text-sm text-slate-500 font-normal"> / night</span>
              </p>
              <DetailSection title="Pricing & Capacity" rows={[
                ['Base Rate', room.room_type_detail?.base_rate != null
                  ? `${formatMoney(room.room_type_detail.base_rate)} / night`
                  : '—'],
                ['Max Occupancy', room.room_type_detail?.max_occupancy
                  ? `${room.room_type_detail.max_occupancy} guests`
                  : 'N/A'],
                ['Bed Type', room.room_type_detail?.bed_type || 'N/A'],
              ]} />
            </div>
          </div>

        ) : (

          /* ── EDIT MODE ── */
          <div className="max-w-2xl bg-white rounded-2xl border border-slate-100 shadow-sm p-6 space-y-5">
            <FormSection title="Room Details">
              <div>
                <label className={labelClass}>Room Number *</label>
                <input
                  value={formData.room_number}
                  onChange={(e) => setFormData({ ...formData, room_number: e.target.value })}
                  required
                  className={inputClass}
                />
              </div>

              <div>
                <label className={labelClass}>Room Type</label>
                <select
                  value={formData.room_type}
                  onChange={(e) => setFormData({ ...formData, room_type: e.target.value })}
                  className={inputClass}
                >
                  <option value="">— No type assigned —</option>
                  {roomTypes.map((rt) => (
                    <option key={rt.id} value={rt.id}>
                      {rt.name} — {formatMoney(rt.base_rate)}/night · {rt.max_occupancy} guests
                    </option>
                  ))}
                </select>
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
                  disabled={!canStatus}
                  onChange={(e) => setFormData({ ...formData, status: e.target.value })}
                  className={inputClass}
                >
                  {STATUS_OPTIONS.map((s) => (
                    <option key={s.value} value={s.value}>
                      {s.value} — {s.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className={labelClass}>Notes</label>
                <textarea
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                  rows={3}
                  className={`${inputClass} resize-none`}
                  placeholder="Optional notes about this room..."
                />
              </div>
            </FormSection>

            <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
              <button type="button" onClick={cancelEdit} className={btnSecondary}>Cancel</button>
              <button type="button" onClick={handleSave} disabled={saving} className={btnPrimary}>
                {saving ? 'Saving…' : 'Save Changes'}
              </button>
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmDelete}
        title="Delete Room"
        message={<>Delete <span className="font-semibold text-slate-700">Room {room.room_number}</span>? This action cannot be undone.</>}
        busy={deleting}
        onConfirm={handleDelete}
        onCancel={() => setConfirmDelete(false)}
      />
    </Layout>
  );
}
