'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import { formatMoney } from '@/lib/format';
import { guestService } from '@/lib/services';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { GUEST_ID_PERMISSION, withoutGuestIdUnlessAllowed } from '@/lib/guestId';
import clsx from 'clsx';
import {
  PlusIcon, EyeIcon, PencilSquareIcon, TrashIcon,
  UserIcon, ChevronLeftIcon, ChevronRightIcon,
  IdentificationIcon, MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, DetailSection, ConfirmDialog, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
  thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import { hotelTime } from '@/lib/dates';

/* ── Types ── */
interface Guest {
  id: number;
  first_name: string;
  last_name: string;
  full_name?: string;
  email?: string;
  phone: string;
  gender?: string;
  date_of_birth?: string;
  nationality?: string;
  id_type?: string;
  id_number?: string;
  address?: string;
  city?: string;
  state?: string;
  country?: string;
  postal_code?: string;
  vip_level?: number;
  is_blacklisted?: boolean;
  total_stays?: number;
  total_revenue?: string | number;
  created_at?: string;
}

const GENDER_OPTIONS = [
  { value: '', label: '— Select —' },
  { value: 'M', label: 'Male' },
  { value: 'F', label: 'Female' },
  { value: 'O', label: 'Other' },
];

const ID_TYPE_OPTIONS = [
  { value: '', label: '— Select —' },
  { value: 'PASSPORT', label: 'Passport' },
  { value: 'NATIONAL_ID', label: 'National ID' },
  { value: 'DRIVING_LICENSE', label: "Driver's License" },
  { value: 'RESIDENCE_PERMIT', label: 'Residence Permit' },
  { value: 'OTHER', label: 'Other' },
];

const EMPTY_FORM = {
  first_name: '',
  last_name: '',
  email: '',
  phone: '',
  gender: '',
  date_of_birth: '',
  nationality: '',
  id_type: '',
  id_number: '',
  address: '',
  city: '',
  state: '',
  country: '',
  postal_code: '',
};

/* ── Auto-generate guest ID ── */
function generateGuestId(): string {
  const now = hotelTime();
  const yr = now.getFullYear();
  const mo = String(now.getMonth() + 1).padStart(2, '0');
  const rand = Math.random().toString(36).substring(2, 6).toUpperCase();
  return `GX-${yr}${mo}-${rand}`;
}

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
export default function GuestsPage() {
  const { can } = usePermissions();
  const canEdit = can('guests.edit');     // create / edit
  const canDelete = can('guests.delete');
  // ID type / number only with guests.documents: the server leaves them out for others
  // and ignores them in their edits, so they are neither shown nor sent.
  const canSeeId = can(GUEST_ID_PERMISSION);
  const [guests, setGuests] = useState<Guest[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState('');

  // Panels
  const [editingId, setEditingId] = useState<number | 'new' | null>(null);
  const [viewingGuest, setViewingGuest] = useState<Guest | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<Guest | null>(null);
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

  const load = async (searchTerm?: string) => {
    setLoading(true);
    try {
      const params = searchTerm ? { search: searchTerm } : {};
      const data = await guestService.getAll(params);
      setGuests(data.results || data);
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to load guests'), false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // /guests?new=1 (from /guests/new) opens the form
    if (canEdit && new URLSearchParams(window.location.search).get('new') === '1') openNew();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { setPage(1); }, [search, perPage]);

  const totalPages = Math.max(1, Math.ceil(guests.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = guests.slice((safePage - 1) * perPage, safePage * perPage);

  /* ── Panel helpers ── */
  const openNew = () => {
    setForm(canSeeId ? { ...EMPTY_FORM, id_number: generateGuestId() } : EMPTY_FORM);
    setEditingId('new');
  };
  const openEdit = (g: Guest) => {
    setForm({
      first_name: g.first_name,
      last_name: g.last_name,
      email: g.email ?? '',
      phone: g.phone,
      gender: g.gender ?? '',
      date_of_birth: g.date_of_birth ?? '',
      nationality: g.nationality ?? '',
      id_type: g.id_type ?? '',
      id_number: g.id_number ?? '',
      address: g.address ?? '',
      city: g.city ?? '',
      state: g.state ?? '',
      country: g.country ?? '',
      postal_code: g.postal_code ?? '',
    });
    setEditingId(g.id);
  };
  const closePanel = () => setEditingId(null);

  const inp = (key: keyof typeof EMPTY_FORM) => ({
    value: form[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  /* ── Save ── */
  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.first_name.trim()) { showToast('First name is required', false); return; }
    if (!form.last_name.trim()) { showToast('Last name is required', false); return; }
    if (!form.phone.trim()) { showToast('Phone number is required', false); return; }
    setSaving(true);
    try {
      const payload: any = withoutGuestIdUnlessAllowed({
        first_name: form.first_name,
        last_name: form.last_name,
        phone: form.phone,
        gender: form.gender || undefined,
        date_of_birth: form.date_of_birth || undefined,
        nationality: form.nationality || undefined,
        id_type: form.id_type || undefined,
        id_number: form.id_number || undefined,
        address: form.address || undefined,
        city: form.city || undefined,
        state: form.state || undefined,
        country: form.country || undefined,
        postal_code: form.postal_code || undefined,
      }, canSeeId);
      if (form.email) payload.email = form.email;
      if (editingId === 'new') {
        await guestService.create(payload);
        showToast('Guest created successfully');
      } else {
        await guestService.update(editingId as number, payload);
        showToast('Guest updated successfully');
      }
      closePanel();
      await load(search || undefined);
    } catch (err: any) {
      showToast(apiErrorMessage(err, 'Failed to save guest'), false);
    } finally {
      setSaving(false);
    }
  };

  /* ── Delete ── */
  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await guestService.delete(deleteConfirm.id);
      showToast(`"${deleteConfirm.first_name} ${deleteConfirm.last_name}" deleted`);
      setDeleteConfirm(null);
      setViewingGuest(null);
      await load(search || undefined);
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, 'Failed to delete guest'), false);
    }
  };

  /* ── Search ── */
  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    load(search || undefined);
  };

  const genderLabel = (g?: string) => GENDER_OPTIONS.find((o) => o.value === g)?.label ?? g ?? '—';
  const idTypeLabel = (t?: string) => ID_TYPE_OPTIONS.find((o) => o.value === t)?.label ?? t ?? '—';
  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">

        {/* Toast */}
        <Toast toast={toast} />

        <PageHeader
          icon={UserIcon}
          title="Guests"
          subtitle={`${guests.length} guest${guests.length !== 1 ? 's' : ''}`}
          actions={canEdit ? (
            <button onClick={openNew} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> New Guest
            </button>
          ) : undefined}
        />

        <StatGrid cols={3}>
          <StatCard label="Total Guests" value={guests.length} />
          <StatCard label="VIP" value={guests.filter(g => (g.vip_level ?? 0) > 0).length} tone="violet" />
          <StatCard label="Blacklisted" value={guests.filter(g => g.is_blacklisted).length} tone="red" />
        </StatGrid>

        {/* Search */}
        <form onSubmit={handleSearch} className="flex gap-2">
          <div className="relative flex-1">
            <MagnifyingGlassIcon className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={canSeeId ? 'Search by name, email, phone or ID…' : 'Search by name, email or phone…'}
              className="w-full pl-9 pr-3 py-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-300"
            />
          </div>
          <button type="submit" className={btnSecondary}>
            Search
          </button>
        </form>

        {/* Table */}
        {loading ? (
          <LoadingState />
        ) : guests.length === 0 ? (
          <EmptyState icon={UserIcon} title="No guests found" text="Add your first guest to get started" />
        ) : (
          <>
            <TableCard>
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Guest</th>
                    <th className={clsx(thClass, 'hidden sm:table-cell')}>Phone</th>
                    <th className={clsx(thClass, 'hidden md:table-cell')}>Nationality</th>
                    {canSeeId && <th className={clsx(thClass, 'hidden md:table-cell')}>ID Number</th>}
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>Stays</th>
                    <th className={clsx(thClass, 'text-right')}>Actions</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((guest) => (
                    <tr key={guest.id} className={clsx(trClass, 'cursor-pointer')}
                      onClick={() => setViewingGuest(guest)}>
                      <td className={tdClass}>
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-full bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center text-white font-bold text-xs flex-shrink-0">
                            {guest.first_name[0]}{guest.last_name[0]}
                          </div>
                          <div>
                            <p className="font-semibold text-slate-800 leading-tight">{guest.first_name} {guest.last_name}</p>
                            {guest.email && <p className="text-xs text-slate-400 leading-tight">{guest.email}</p>}
                          </div>
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'text-slate-600 text-xs hidden sm:table-cell')}>{guest.phone}</td>
                      <td className={clsx(tdClass, 'text-slate-500 text-xs hidden md:table-cell')}>{guest.nationality || '—'}</td>
                      {canSeeId && (
                        <td className={clsx(tdClass, 'hidden md:table-cell')}>
                          {guest.id_number ? (
                            <span className="inline-flex items-center gap-1 text-xs font-mono bg-slate-100 text-slate-600 px-2 py-0.5 rounded-md">
                              <IdentificationIcon className="w-3 h-3" /> {guest.id_number}
                            </span>
                          ) : <span className="text-slate-400 text-xs">—</span>}
                        </td>
                      )}
                      <td className={clsx(tdClass, 'text-slate-500 text-xs hidden lg:table-cell')}>{guest.total_stays ?? 0}</td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <div className="flex items-center justify-end gap-0.5" onClick={(e) => e.stopPropagation()}>
                          <button onClick={() => setViewingGuest(guest)} title="View"
                            className="p-1.5 rounded-lg text-blue-500 hover:text-blue-700 hover:bg-blue-50 transition-colors">
                            <EyeIcon className="w-4 h-4" />
                          </button>
                          {canEdit && (
                            <button onClick={() => openEdit(guest)} title="Edit"
                              className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                              <PencilSquareIcon className="w-4 h-4" />
                            </button>
                          )}
                          {canDelete && (
                            <button onClick={() => setDeleteConfirm(guest)} title="Delete"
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
            <Pagination total={guests.length} safePage={safePage} perPage={perPage} totalPages={totalPages}
              onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}

      </div>

      {/* ── Create / Edit slide-over ── */}
      <SlideOver
        open={editingId !== null}
        onClose={closePanel}
        icon={UserIcon}
        title={editingId === 'new' ? 'Add New Guest' : 'Edit Guest'}
        subtitle={editingId === 'new' ? 'Fill in the details below' : 'Update guest details'}
        onSubmit={handleSave}
        wide
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editingId === 'new' ? 'Create Guest' : 'Save Changes'} />}
      >
        <FormSection title="Personal Info">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>First Name *</label>
              <input {...inp('first_name')} required placeholder="John" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>Last Name *</label>
              <input {...inp('last_name')} required placeholder="Doe" className={inputClass} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Gender</label>
              <select {...inp('gender')} className={inputClass}>
                {GENDER_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </div>
            <div>
              <label className={labelClass}>Date of Birth</label>
              <input {...inp('date_of_birth')} type="date" className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass}>Nationality</label>
            <input {...inp('nationality')} placeholder="e.g. Tanzanian" className={inputClass} />
          </div>
        </FormSection>

        <FormSection title="Contact">
          <div>
            <label className={labelClass}>Phone *</label>
            <input {...inp('phone')} required placeholder="+255 712 345 678" className={inputClass} />
          </div>
          <div>
            <label className={labelClass}>Email <span className="text-gray-400 font-normal">(optional)</span></label>
            <input {...inp('email')} type="email" placeholder="john@example.com" className={inputClass} />
          </div>
        </FormSection>

        {canSeeId && <FormSection title="Identity">
          <div>
            <label className={labelClass}>ID Type</label>
            <select {...inp('id_type')} className={inputClass}>
              {ID_TYPE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </div>
          <div>
            <label className={clsx(labelClass, 'flex items-center justify-between')}>
              <span>ID Number</span>
              {editingId === 'new' && (
                <button type="button" onClick={() => setForm((p) => ({ ...p, id_number: generateGuestId() }))}
                  className="text-brand-600 hover:text-brand-700 text-xs font-medium">↻ Regenerate</button>
              )}
            </label>
            <input {...inp('id_number')} placeholder="Auto-generated" className={clsx(inputClass, 'font-mono bg-gray-50')} />
          </div>
        </FormSection>}

        <FormSection title="Address (optional)">
          <div>
            <label className={labelClass}>Street Address</label>
            <input {...inp('address')} placeholder="123 Main Street" className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>City</label>
              <input {...inp('city')} placeholder="Dar es Salaam" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>State / Region</label>
              <input {...inp('state')} placeholder="Tanzania" className={inputClass} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Country</label>
              <input {...inp('country')} placeholder="Tanzania" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>Postal Code</label>
              <input {...inp('postal_code')} placeholder="00100" className={inputClass} />
            </div>
          </div>
        </FormSection>
      </SlideOver>

      {/* ── View slide-over ── */}
      <SlideOver
        open={!!viewingGuest}
        onClose={() => setViewingGuest(null)}
        iconContent={viewingGuest ? `${viewingGuest.first_name[0]}${viewingGuest.last_name[0]}` : undefined}
        title={viewingGuest ? `${viewingGuest.first_name} ${viewingGuest.last_name}` : ''}
        subtitle={viewingGuest?.email || viewingGuest?.phone}
        footer={viewingGuest && <>
          {canEdit && (
            <button onClick={() => { setViewingGuest(null); openEdit(viewingGuest); }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors">
              <PencilSquareIcon className="w-4 h-4" /> Edit
            </button>
          )}
          {canDelete && (
            <button onClick={() => { setDeleteConfirm(viewingGuest); setViewingGuest(null); }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-red-600 border border-red-200 hover:bg-red-50 transition-colors">
              <TrashIcon className="w-4 h-4" /> Delete
            </button>
          )}
          <button onClick={() => setViewingGuest(null)}
            className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            Close
          </button>
        </>}
      >
        {viewingGuest && <>
          {viewingGuest.is_blacklisted && (
            <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-2.5 text-sm font-semibold text-red-700">
              ⚠ This guest is blacklisted
            </div>
          )}
          <DetailSection title="Personal Info" rows={[
            ['Full Name', `${viewingGuest.first_name} ${viewingGuest.last_name}`],
            ['Gender', genderLabel(viewingGuest.gender)],
            ['Date of Birth', viewingGuest.date_of_birth ?? '—'],
            ['Nationality', viewingGuest.nationality ?? '—'],
          ]} />
          <DetailSection title="Contact" rows={[
            ['Phone', viewingGuest.phone],
            ['Email', viewingGuest.email ?? '—'],
          ]} />
          {canSeeId && <DetailSection title="Identity" rows={[
            ['ID Type', idTypeLabel(viewingGuest.id_type)],
            ['ID Number', viewingGuest.id_number ?? '—'],
          ]} />}
          <DetailSection title="Address" rows={[
            ['Address', viewingGuest.address ?? '—'],
            ['City', viewingGuest.city ?? '—'],
            ['State / Region', viewingGuest.state ?? '—'],
            ['Country', viewingGuest.country ?? '—'],
            ['Postal Code', viewingGuest.postal_code ?? '—'],
          ]} />
          <DetailSection title="Stay History" rows={[
            ['Total Stays', String(viewingGuest.total_stays ?? 0)],
            ['Total Revenue', viewingGuest.total_revenue != null ? formatMoney(viewingGuest.total_revenue) : '—'],
            ['VIP Level', String(viewingGuest.vip_level ?? 0)],
          ]} />
        </>}
      </SlideOver>

      {/* ── Delete confirmation modal ── */}
      <ConfirmDialog
        open={!!deleteConfirm}
        title="Delete Guest"
        message={<>Are you sure you want to delete <span className="font-semibold text-slate-700">&ldquo;{deleteConfirm?.first_name} {deleteConfirm?.last_name}&rdquo;</span>? This cannot be undone.</>}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
