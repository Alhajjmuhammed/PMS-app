'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Layout from '@/components/Layout';
import { moneyOrDash } from '@/lib/format';
import { roomTypeService } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import clsx from 'clsx';
import {
  PlusIcon, EyeIcon, PencilSquareIcon, TrashIcon,
  TagIcon, ChevronLeftIcon, ChevronRightIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, TableCard, LoadingState, EmptyState, SlideOver, SlideOverActions, FormSection,
  DetailSection, ConfirmDialog, Toast, btnPrimary, btnSecondary,
  thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

/* ── Types ── */
interface RoomTypeAmenity {
  id?: number;
  amenity_name?: string;
  amenity?: number;
  amenity_category?: string;
}

interface RoomType {
  id: number;
  name: string;
  code: string;
  description?: string;
  base_rate: number;
  max_occupancy: number;
  bed_type?: string;
  amenities?: RoomTypeAmenity[];
}

const EMPTY_FORM = {
  name: '',
  code: '',
  description: '',
  base_rate: '',
  max_occupancy: '',
  bed_type: '',
};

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

export default function RoomTypesPage() {
  const router = useRouter();
  const [roomTypes, setRoomTypes] = useState<RoomType[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const { can } = usePermissions();
  const canEdit = can('rooms.edit');
  const canDelete = can('rooms.delete');

  // Panels
  const [editingId, setEditingId] = useState<number | 'new' | null>(null);
  const [viewingType, setViewingType] = useState<RoomType | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<RoomType | null>(null);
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
      const data = await roomTypeService.getAll();
      setRoomTypes(data.results || data);
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to load room types'), false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);
  useEffect(() => { setPage(1); }, [perPage]);

  const totalPages = Math.max(1, Math.ceil(roomTypes.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = roomTypes.slice((safePage - 1) * perPage, safePage * perPage);

  /* ── Panel helpers ── */
  const openNew = () => {
    setForm(EMPTY_FORM);
    setEditingId('new');
  };
  const openEdit = (rt: RoomType) => {
    setForm({
      name: rt.name,
      code: rt.code ?? '',
      description: rt.description ?? '',
      base_rate: String(rt.base_rate ?? ''),
      max_occupancy: String(rt.max_occupancy ?? ''),
      bed_type: rt.bed_type ?? '',
    });
    setEditingId(rt.id);
  };
  const closePanel = () => setEditingId(null);

  const inp = (key: keyof typeof EMPTY_FORM) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  /* ── Save ── */
  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name.trim()) { showToast('Name is required', false); return; }
    if (!form.code.trim() || form.code.trim().length < 2) { showToast('Code must be at least 2 characters', false); return; }
    if (!form.base_rate || isNaN(Number(form.base_rate))) { showToast('Valid base rate is required', false); return; }
    if (!form.max_occupancy || isNaN(Number(form.max_occupancy))) { showToast('Valid max occupancy is required', false); return; }
    setSaving(true);
    try {
      const payload: any = {
        name: form.name,
        code: form.code.trim().toUpperCase(),
        description: form.description,
        base_rate: parseFloat(form.base_rate),
        max_occupancy: parseInt(form.max_occupancy),
        bed_type: form.bed_type,
      };
      if (editingId === 'new') {
        await roomTypeService.create(payload);
        showToast('Room type created successfully');
      } else {
        await roomTypeService.update(editingId as number, payload);
        showToast('Room type updated successfully');
      }
      closePanel();
      await load();
    } catch (err: any) {
      showToast(apiErrorMessage(err, 'Failed to save room type'), false);
    } finally {
      setSaving(false);
    }
  };

  /* ── Delete ── */
  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await roomTypeService.delete(deleteConfirm.id);
      showToast(`"${deleteConfirm.name}" deleted`);
      setDeleteConfirm(null);
      setViewingType(null);
      await load();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, 'Failed to delete room type'), false);
    }
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={TagIcon}
          title="Room Types"
          subtitle={`${roomTypes.length} type${roomTypes.length !== 1 ? 's' : ''}`}
          crumbs={[{ label: 'Rooms', href: '/rooms' }]}
          actions={<>
            <button onClick={() => router.push('/rooms')} className={btnSecondary}>Rooms</button>
            {canEdit && (
              <button onClick={openNew} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> New Room Type
              </button>
            )}
          </>}
        />

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : roomTypes.length === 0 ? (
          <EmptyState icon={TagIcon} title="No room types yet" text={canEdit ? 'Add your first room type to get started' : undefined} />
        ) : (
          <>
            <TableCard>
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Name</th>
                    <th className={clsx(thClass, 'hidden sm:table-cell')}>Bed Type</th>
                    <th className={thClass}>Base Rate</th>
                    <th className={clsx(thClass, 'hidden md:table-cell')}>Occupancy</th>
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>Amenities</th>
                    <th className={clsx(thClass, 'text-right')}>Actions</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((rt) => (
                    <tr key={rt.id} className={clsx(trClass, 'cursor-pointer')} onClick={() => setViewingType(rt)}>
                      <td className={tdClass}>
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center text-white flex-shrink-0">
                            <TagIcon className="w-4 h-4" />
                          </div>
                          <div>
                            <p className="font-semibold text-slate-800">{rt.name}</p>
                            {rt.description && <p className="text-xs text-slate-400 truncate max-w-[180px]">{rt.description}</p>}
                          </div>
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'text-xs text-slate-500 hidden sm:table-cell')}>{rt.bed_type || '—'}</td>
                      <td className={tdClass}>
                        <span className="text-sm font-semibold text-slate-700">{moneyOrDash(rt.base_rate)}</span>
                        <span className="text-xs text-slate-400">/night</span>
                      </td>
                      <td className={clsx(tdClass, 'text-xs text-slate-500 hidden md:table-cell')}>{rt.max_occupancy} guest{rt.max_occupancy !== 1 ? 's' : ''}</td>
                      <td className={clsx(tdClass, 'hidden lg:table-cell')}>
                        <div className="flex flex-wrap gap-1">
                          {(rt.amenities ?? []).slice(0, 3).map((a, i) => (
                            <span key={i} className="px-2 py-0.5 bg-brand-50 text-brand-700 rounded-full text-xs font-medium">{a.amenity_name}</span>
                          ))}
                          {(rt.amenities?.length ?? 0) > 3 && (
                            <span className="px-2 py-0.5 bg-slate-100 text-slate-500 rounded-full text-xs">+{(rt.amenities?.length ?? 0) - 3}</span>
                          )}
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <div className="flex items-center justify-end gap-0.5" onClick={(e) => e.stopPropagation()}>
                          <button onClick={() => setViewingType(rt)} title="View"
                            className="p-1.5 rounded-lg text-blue-500 hover:text-blue-700 hover:bg-blue-50 transition-colors">
                            <EyeIcon className="w-4 h-4" />
                          </button>
                          {canEdit && (
                            <button onClick={() => openEdit(rt)} title="Edit"
                              className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                              <PencilSquareIcon className="w-4 h-4" />
                            </button>
                          )}
                          {canDelete && (
                            <button onClick={() => setDeleteConfirm(rt)} title="Delete"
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
            <Pagination total={roomTypes.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}

      </div>

      {/* ── Create / Edit slide-over ── */}
      <SlideOver
        open={editingId !== null}
        onClose={closePanel}
        icon={TagIcon}
        title={editingId === 'new' ? 'Add Room Type' : 'Edit Room Type'}
        subtitle={editingId === 'new' ? 'Fill in the details below' : 'Update room type details'}
        onSubmit={handleSave}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editingId === 'new' ? 'Create Type' : 'Save Changes'} />}
      >
        <FormSection title="Basic Info">
          <div>
            <label className={labelClass}>Name *</label>
            <input {...inp('name')} required placeholder="e.g. Deluxe King" className={inputClass} />
          </div>
          <div>
            <label className={labelClass}>Code * <span className="text-gray-400 font-normal">(short unique code, e.g. DLX, STD)</span></label>
            <input {...inp('code')} required placeholder="DLX" maxLength={20} className={clsx(inputClass, 'uppercase')} />
          </div>
          <div>
            <label className={labelClass}>Description</label>
            <textarea {...inp('description')} rows={3} placeholder="Optional description…" className={clsx(inputClass, 'resize-none')} />
          </div>
        </FormSection>
        <FormSection title="Pricing & Capacity">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Base Rate per Night *</label>
              <input {...inp('base_rate')} type="number" min="0" step="0.01" required placeholder="150.00" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>Max Occupancy *</label>
              <input {...inp('max_occupancy')} type="number" min="1" required placeholder="2" className={inputClass} />
            </div>
          </div>
        </FormSection>
        <FormSection title="Room Features">
          <div>
            <label className={labelClass}>Bed Type</label>
            <input {...inp('bed_type')} placeholder="e.g. King, Twin, Queen" className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>

      {/* ── View slide-over ── */}
      <SlideOver
        open={!!viewingType}
        onClose={() => setViewingType(null)}
        icon={TagIcon}
        title={viewingType?.name ?? ''}
        subtitle={viewingType ? `${viewingType.code}${viewingType.description ? ` · ${viewingType.description}` : ''}` : undefined}
        footer={viewingType && <>
          {canEdit && (
            <button onClick={() => { setViewingType(null); openEdit(viewingType); }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors">
              <PencilSquareIcon className="w-4 h-4" /> Edit
            </button>
          )}
          {canDelete && (
            <button onClick={() => { setDeleteConfirm(viewingType); setViewingType(null); }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-red-600 border border-red-200 hover:bg-red-50 transition-colors">
              <TrashIcon className="w-4 h-4" /> Delete
            </button>
          )}
          <button onClick={() => setViewingType(null)} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            Close
          </button>
        </>}
      >
        {viewingType && <>
          <DetailSection title="Details" rows={[
            ['Code', viewingType.code],
            ['Base Rate', `${moneyOrDash(viewingType.base_rate)}/night`],
            ['Max Occupancy', `${viewingType.max_occupancy} guest${viewingType.max_occupancy !== 1 ? 's' : ''}`],
            ['Bed Type', viewingType.bed_type || '—'],
          ]} />
          {(viewingType.amenities ?? []).length > 0 && (
            <section>
              <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">Amenities</p>
              <div className="flex flex-wrap gap-2">
                {(viewingType.amenities ?? []).map((a, i) => (
                  <span key={i} className="px-3 py-1 bg-brand-50 text-brand-700 rounded-full text-xs font-medium">{a.amenity_name}</span>
                ))}
              </div>
            </section>
          )}
        </>}
      </SlideOver>

      {/* ── Delete confirmation modal ── */}
      <ConfirmDialog
        open={!!deleteConfirm}
        title="Delete Room Type"
        message={<>Are you sure you want to delete <span className="font-semibold text-slate-700">&ldquo;{deleteConfirm?.name}&rdquo;</span>? Rooms using this type will be affected.</>}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
