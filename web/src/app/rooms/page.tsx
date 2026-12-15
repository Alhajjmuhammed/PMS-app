'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { formatMoney, moneyOrDash } from '@/lib/format';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { roomService, roomTypeService, floorService, Room } from '@/lib/services';
import clsx from 'clsx';
import {
  PlusIcon, EyeIcon, PencilSquareIcon, TrashIcon,
  CheckCircleIcon, HomeModernIcon, ChevronLeftIcon, ChevronRightIcon,
  Squares2X2Icon, SparklesIcon, UserIcon, UserMinusIcon, WrenchScrewdriverIcon, NoSymbolIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, DetailSection, ConfirmDialog, Toast, btnPrimary, btnSecondary,
} from '@/components/ui';

/* ── Constants ── */
const STATUS_OPTIONS = [
  { value: 'VC', label: 'Vacant Clean' },
  { value: 'VD', label: 'Vacant Dirty' },
  { value: 'OC', label: 'Occupied Clean' },
  { value: 'OD', label: 'Occupied Dirty' },
  { value: 'OOO', label: 'Out of Order' },
  { value: 'OOS', label: 'Out of Service' },
];

const STATUS_COLORS: Record<string, string> = {
  VC:  'bg-emerald-100 text-emerald-700',
  VD:  'bg-amber-100 text-amber-700',
  OC:  'bg-blue-100 text-blue-700',
  OD:  'bg-orange-100 text-orange-700',
  OOO: 'bg-red-100 text-red-700',
  OOS: 'bg-slate-100 text-slate-600',
};

function StatusBadge({ status }: { status: string }) {
  const label = STATUS_OPTIONS.find((s) => s.value === status)?.label ?? status;
  return (
    <span className={clsx('text-xs font-semibold px-2.5 py-0.5 rounded-full', STATUS_COLORS[status] ?? 'bg-slate-100 text-slate-600')}>
      {label}
    </span>
  );
}

const EMPTY_FORM = { room_number: '', room_type: '', floor: '', status: 'VC', notes: '' };

/* ── Pagination ── */
function Pagination({ total, safePage, perPage, totalPages, onPageChange, onPerPageChange }: any) {
  if (total === 0) return null;
  const start = (safePage - 1) * perPage + 1;
  const end = Math.min(safePage * perPage, total);
  return (
    <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <span>Rows per page:</span>
        <select value={perPage} onChange={(e) => onPerPageChange(Number(e.target.value))}
          className="border border-slate-200 rounded-lg px-2 py-1 text-sm text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-blue-300">
          {[5, 10, 20, 50].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-sm text-slate-500">{start}–{end} of {total}</span>
        <div className="flex items-center gap-1">
          <button onClick={() => onPageChange(Math.max(1, safePage - 1))} disabled={safePage === 1}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
            <ChevronLeftIcon className="w-4 h-4" />
          </button>
          {Array.from({ length: totalPages }).map((_, i) => {
            const pg = i + 1;
            const near = pg === 1 || pg === totalPages || Math.abs(pg - safePage) <= 1;
            const gap = !near && (pg === 2 || pg === totalPages - 1);
            if (!near && !gap) return null;
            if (gap) return <span key={pg} className="px-1 text-slate-400 text-sm">…</span>;
            return (
              <button key={pg} onClick={() => onPageChange(pg)}
                className={clsx('w-8 h-8 rounded-lg text-sm font-semibold transition-colors',
                  pg === safePage ? 'bg-blue-600 text-white shadow-sm' : 'border border-slate-200 text-slate-600 hover:bg-slate-100')}>
                {pg}
              </button>
            );
          })}
          <button onClick={() => onPageChange(Math.min(totalPages, safePage + 1))} disabled={safePage === totalPages}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
            <ChevronRightIcon className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Page ── */
export default function RoomsPage() {
  const router = useRouter();
  const { can } = usePermissions();
  const canEdit = can('rooms.edit');
  const canDelete = can('rooms.delete');
  const canStatus = can('rooms.status');
  // Status-only users (housekeeping) open the panel to change the status only.
  const canOpenEdit = canEdit || canStatus;
  const [rooms, setRooms] = useState<Room[]>([]);
  const [roomTypes, setRoomTypes] = useState<any[]>([]);
  const [floors, setFloors] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusFilter, setStatusFilter] = useState('all');

  // Panels
  const [editingId, setEditingId] = useState<number | 'new' | null>(null);
  const [viewingRoom, setViewingRoom] = useState<Room | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<Room | null>(null);
  const [form, setForm] = useState<typeof EMPTY_FORM>(EMPTY_FORM);

  // Toast
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  // Pagination
  const [perPage, setPerPage] = useState(10);
  const [page, setPage] = useState(1);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = async () => {
    setLoading(true);
    try {
      const params = statusFilter !== 'all' ? { status: statusFilter } : {};
      const [roomsData, typesData, floorsData] = await Promise.all([
        roomService.getAll(params),
        roomTypeService.getAll().catch(() => []),
        floorService.getAll().catch(() => ({ results: [] })),
      ]);
      setRooms(roomsData.results || roomsData);
      setRoomTypes(typesData.results || typesData);
      setFloors((floorsData as any).results || floorsData || []);
    } catch (err: any) {
      showToast(`Failed to load rooms: ${apiErrorMessage(err)}`, false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [statusFilter]);
  useEffect(() => { setPage(1); }, [statusFilter, perPage]);

  const filtered = rooms;
  const totalPages = Math.max(1, Math.ceil(filtered.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = filtered.slice((safePage - 1) * perPage, safePage * perPage);

  /* ── Panel open/close ── */
  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditingId('new');
  };
  const openEdit = (r: Room) => {
    setForm({
      room_number: r.room_number,
      room_type: String((r as any).room_type ?? ''),
      floor: String((r as any).floor ?? ''),
      status: r.status,
      notes: (r as any).notes ?? '',
    });
    setEditingId(r.id);
  };
  const closePanel = () => setEditingId(null);

  /* ── Save ── */
  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.room_number.trim()) { showToast('Room number is required', false); return; }
    if (editingId === 'new' && !form.room_type) { showToast('Room type is required', false); return; }
    setSaving(true);
    try {
      const payload: any = {
        room_number: form.room_number,
        status: form.status,
        notes: form.notes,
      };
      if (form.room_type) payload.room_type = parseInt(form.room_type);
      if (form.floor) payload.floor = parseInt(form.floor); else payload.floor = null;

      if (editingId === 'new') {
        await roomService.create(payload);
        showToast('Room created successfully');
      } else {
        // status is changed through the room-status endpoint (logged), not the edit
        const { status: newStatus, ...fields } = payload;
        if (canEdit) await roomService.update(editingId as number, fields);
        const original = rooms.find((r: any) => r.id === editingId);
        if (canStatus && newStatus && original && original.status !== newStatus) {
          await roomService.updateStatus(editingId as number, newStatus);
        }
        showToast('Room updated successfully');
      }
      closePanel();
      await load();
    } catch (err: any) {
      showToast(apiErrorMessage(err, 'Failed to save room'), false);
    } finally {
      setSaving(false);
    }
  };

  /* ── Delete ── */
  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await roomService.delete(deleteConfirm.id);
      showToast(`Room ${deleteConfirm.room_number} deleted`);
      setDeleteConfirm(null);
      setViewingRoom(null);
      await load();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, 'Failed to delete room'), false);
    }
  };

  const inp = (key: keyof typeof EMPTY_FORM) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={HomeModernIcon}
          title="Rooms"
          subtitle={`${filtered.length} room${filtered.length !== 1 ? 's' : ''}${statusFilter !== 'all' ? ` · ${statusFilter}` : ''}`}
          actions={<>
            <button onClick={() => router.push('/rooms/types')} className={btnSecondary}>Room Types</button>
            {canEdit && (
              <button onClick={openNew} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> New Room
              </button>
            )}
          </>}
        />

        <StatGrid>
          <StatCard label="Total Rooms" value={rooms.length} />
          <StatCard label="Vacant Clean" value={rooms.filter(r => r.status === 'VC').length} tone="green" />
          <StatCard label="Occupied" value={rooms.filter(r => ['OC', 'OD'].includes(r.status)).length} tone="brand" />
          <StatCard label="Out of Order" value={rooms.filter(r => r.status === 'OOO').length} tone="red" />
        </StatGrid>

        <Tabs
          active={statusFilter}
          onChange={setStatusFilter}
          tabs={[
            { key: 'all', label: 'All', icon: Squares2X2Icon, count: rooms.length },
            { key: 'VC', label: 'Vacant Clean', icon: CheckCircleIcon, count: rooms.filter(r => r.status === 'VC').length },
            { key: 'VD', label: 'Vacant Dirty', icon: SparklesIcon, count: rooms.filter(r => r.status === 'VD').length },
            { key: 'OC', label: 'Occupied Clean', icon: UserIcon, count: rooms.filter(r => r.status === 'OC').length },
            { key: 'OD', label: 'Occupied Dirty', icon: UserMinusIcon, count: rooms.filter(r => r.status === 'OD').length },
            { key: 'OOO', label: 'Out of Order', icon: WrenchScrewdriverIcon, count: rooms.filter(r => r.status === 'OOO').length },
            { key: 'OOS', label: 'Out of Service', icon: NoSymbolIcon, count: rooms.filter(r => r.status === 'OOS').length },
          ]}
        />

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : filtered.length === 0 ? (
          <EmptyState icon={HomeModernIcon} title="No rooms found" />
        ) : (
          <>
            <TableCard>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/60">
                      <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">Room</th>
                      <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider hidden sm:table-cell">Floor</th>
                      <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">Type</th>
                      <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider hidden md:table-cell">Price</th>
                      <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">Status</th>
                      <th className="text-right px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-50">
                    {paginated.map((room) => (
                      <tr key={room.id} className="hover:bg-slate-50/50 transition-colors cursor-pointer" onClick={() => setViewingRoom(room)}>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2.5">
                            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500 to-blue-600 flex items-center justify-center text-white font-bold text-xs flex-shrink-0">
                              {room.room_number}
                            </div>
                            <span className="font-semibold text-slate-800">Room {room.room_number}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-500 text-xs hidden sm:table-cell">{room.floor_name || 'N/A'}</td>
                        <td className="px-4 py-3 text-xs text-slate-600">{room.room_type_name || 'N/A'}</td>
                        <td className="px-4 py-3 text-xs text-slate-500 hidden md:table-cell">
                          {moneyOrDash(room.room_type_detail?.base_rate)}/night
                        </td>
                        <td className="px-4 py-3"><StatusBadge status={room.status} /></td>
                        <td className="px-4 py-3 text-right">
                          <div className="flex items-center justify-end gap-0.5" onClick={(e) => e.stopPropagation()}>
                            <button onClick={() => setViewingRoom(room)} title="View"
                              className="p-1.5 rounded-lg text-blue-500 hover:text-blue-700 hover:bg-blue-50 transition-colors">
                              <EyeIcon className="w-4 h-4" />
                            </button>
                            {canOpenEdit && (
                              <button onClick={() => openEdit(room)} title={canEdit ? 'Edit' : 'Change status'}
                                className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                                <PencilSquareIcon className="w-4 h-4" />
                              </button>
                            )}
                            {canDelete && (
                              <button onClick={() => setDeleteConfirm(room)} title="Delete"
                                className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors">
                                <TrashIcon className="w-4 h-4" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
            </TableCard>
            <Pagination total={filtered.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}

      </div>

        {/* ── Create / Edit slide-over ── */}
        <SlideOver
          open={editingId !== null}
          onClose={closePanel}
          icon={HomeModernIcon}
          title={editingId === 'new' ? 'Add New Room' : canEdit ? 'Edit Room' : 'Change Room Status'}
          subtitle={editingId === 'new' ? 'Fill in the details below' : canEdit ? 'Update room details' : 'You may change the status only'}
          onSubmit={handleSave}
          footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editingId === 'new' ? 'Create Room' : 'Save Changes'} />}
        >
                <section>
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Room Details</p>
                  <div className="space-y-3">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Room Number *</label>
                      <input {...inp('room_number')} required disabled={!canEdit} placeholder="101" className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400" />
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Room Type {editingId === 'new' && '*'}</label>
                      <select {...inp('room_type')} required={editingId === 'new'} disabled={!canEdit} className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400">
                        <option value="">Select a room type…</option>
                        {roomTypes.map((rt) => (
                          <option key={rt.id} value={rt.id}>{rt.name} — {formatMoney(rt.base_rate)}/night · {rt.max_occupancy} guests</option>
                        ))}
                      </select>
                      {roomTypes.length === 0 && canEdit && (
                        <p className="mt-1 text-xs text-amber-600">No room types found. <a href="/rooms/types/new" className="underline">Create one first.</a></p>
                      )}
                    </div>
                  </div>
                </section>
                <section>
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">Location & Status</p>
                  <div className="space-y-3">
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Floor <span className="text-gray-400 font-normal">(optional)</span></label>
                      <select {...inp('floor')} disabled={!canEdit} className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400">
                        <option value="">— No floor assigned —</option>
                        {floors.map((f: any) => (
                          <option key={f.id} value={f.id}>Floor {f.number}{f.name ? ` — ${f.name}` : ''}</option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Status</label>
                      <select {...inp('status')} disabled={editingId !== 'new' && !canStatus} className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400">
                        {STATUS_OPTIONS.map((s) => <option key={s.value} value={s.value}>{s.value} — {s.label}</option>)}
                      </select>
                    </div>
                    <div>
                      <label className="block text-sm font-medium text-gray-700 mb-1">Notes</label>
                      <textarea {...inp('notes')} rows={3} disabled={!canEdit} placeholder="Optional notes…"
                        className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400 resize-none" />
                    </div>
                  </div>
                </section>
        </SlideOver>

        {/* ── View slide-over ── */}
        <SlideOver
          open={!!viewingRoom}
          onClose={() => setViewingRoom(null)}
          iconContent={viewingRoom?.room_number}
          title={`Room ${viewingRoom?.room_number ?? ''}`}
          subtitle={viewingRoom?.room_type_name || 'No room type'}
          footer={viewingRoom && <>
            {canOpenEdit && (
              <button onClick={() => { setViewingRoom(null); openEdit(viewingRoom); }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors">
                <PencilSquareIcon className="w-4 h-4" /> {canEdit ? 'Edit' : 'Change status'}
              </button>
            )}
            {canDelete && (
              <>
                <button onClick={() => { setDeleteConfirm(viewingRoom); setViewingRoom(null); }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-red-600 border border-red-200 hover:bg-red-50 transition-colors">
                  <TrashIcon className="w-4 h-4" /> Delete
                </button>
              </>
            )}
            <button onClick={() => setViewingRoom(null)} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
              Close
            </button>
          </>}
        >
          {viewingRoom && <>
            <div>
              <StatusBadge status={viewingRoom.status} />
            </div>
            <DetailSection title="Room Info" rows={[
              ['Room Number', viewingRoom.room_number],
              ['Floor', viewingRoom.floor_name ?? 'N/A'],
              ['Building', (viewingRoom as any).building_name ?? 'N/A'],
              ['Room Type', viewingRoom.room_type_name ?? 'N/A'],
            ]} />
            <DetailSection title="Pricing & Capacity" rows={[
              ['Base Rate', viewingRoom.room_type_detail?.base_rate != null ? `${formatMoney(viewingRoom.room_type_detail.base_rate)}/night` : '—'],
              ['Max Occupancy', viewingRoom.room_type_detail?.max_occupancy ? `${viewingRoom.room_type_detail.max_occupancy} guests` : '—'],
              ['Bed Type', viewingRoom.room_type_detail?.bed_type ?? '—'],
            ]} />
            {(viewingRoom as any).notes && (
              <section>
                <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Notes</p>
                <p className="text-sm text-slate-600 bg-slate-50 rounded-xl px-4 py-3">{(viewingRoom as any).notes}</p>
              </section>
            )}
          </>}
        </SlideOver>

        {/* ── Delete confirmation modal ── */}
        <ConfirmDialog
          open={!!deleteConfirm}
          title="Delete Room"
          message={<>Are you sure you want to delete <span className="font-semibold text-slate-700">Room {deleteConfirm?.room_number}</span>? This cannot be undone.</>}
          onConfirm={handleDelete}
          onCancel={() => setDeleteConfirm(null)}
        />
    </Layout>
  );
}


