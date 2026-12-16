'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import { useAuth } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import api from '@/lib/api';
import { currencyChoices } from '@/lib/format';
import clsx from 'clsx';
import {
  BuildingOfficeIcon,
  BuildingOffice2Icon,
  PencilSquareIcon,
  TrashIcon,
  EyeIcon,
  NoSymbolIcon,
  PlusIcon,
  MapPinIcon,
  PhoneIcon,
  StarIcon,
  Squares2X2Icon,
  TableCellsIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  Cog6ToothIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, DetailSection, ConfirmDialog, Toast,
  btnPrimary, labelClass, inputClass, thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';
import BuildingsFloors from './BuildingsFloors';
import CurrencyDialog, { currencyQuestion, type CurrencyQuestion } from './CurrencyDialog';
import ExchangeRate from './ExchangeRate';
import HotelPlace, { TaxNumbers, ZanzibarNotice, placeName } from './HotelPlace';
import HotelTaxes from './HotelTaxes';
import LoyaltyPointValue from './LoyaltyPointValue';
import { timeZoneChoices } from '@/lib/dates';
import { msg, t, tCode, tIn } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

interface Property {
  id: number;
  name: string;
  code: string;
  property_type: string;
  address: string;
  city: string;
  state: string;
  country: string;
  postal_code: string;
  phone: string;
  email: string;
  website: string;
  star_rating: number;
  total_rooms: number;
  check_in_time: string;
  no_show_percent: string;
  check_out_time: string;
  currency: string;
  timezone: string;
  tax_id: string;
  vrn: string;
  /** MAINLAND, ZANZIBAR, OTHER; '' = not chosen yet. */
  location: string;
  location_suggestion?: string;
  zra_number: string;
  is_active: boolean;
}

const EMPTY_FORM: Omit<Property, 'id' | 'total_rooms'> = {
  name: '', code: '', property_type: 'HOTEL',
  address: '', city: '', state: '', country: '', postal_code: '',
  phone: '', email: '', website: '',
  star_rating: 3, check_in_time: '14:00', check_out_time: '12:00', no_show_percent: '0',
  currency: 'TZS', timezone: 'Africa/Dar_es_Salaam', tax_id: '', vrn: '', location: '', zra_number: '', is_active: true,
};

const TAX_HINT = msg('Printed on invoices with the hotel name, address, phone and email. Leave empty if the hotel has none.');
const TIME_ZONE_HINT = msg('The hotel\'s clock: "today", payment times and daily reports follow it. Best changed right after a night audit: payments taken near midnight may then be counted on another day in reports.');
const CURRENCY_HINT = msg('The currency all prices and bills are shown in. Changing it does not convert amounts already entered.');

const NO_SHOW_HINT = msg('The part of the room price that the night audit charges when a guest does not arrive. 0 charges nothing. Only a booking that already has a bill can be charged.');

const TYPE_COLORS: Record<string, string> = {
  HOTEL:      'bg-blue-100 text-blue-700',
  RESORT:     'bg-emerald-100 text-emerald-700',
  MOTEL:      'bg-amber-100 text-amber-700',
  HOSTEL:     'bg-violet-100 text-violet-700',
  APARTMENT:  'bg-pink-100 text-pink-700',
  VILLA:      'bg-teal-100 text-teal-700',
  GUESTHOUSE: 'bg-orange-100 text-orange-700',
};

/* ── Module-level helper components (stable references) ── */
function Stars({ rating }: { rating: number }) {
  return (
    <div className="flex items-center gap-0.5">
      {Array.from({ length: 5 }).map((_, i) => (
        <StarIcon key={i} className={clsx('w-3 h-3', i < rating ? 'text-amber-400 fill-amber-400' : 'text-slate-200')} />
      ))}
    </div>
  );
}

function StatusBadge({ p }: { p: Property }) {
  return (
    <span
      className={clsx(
        'text-xs font-semibold px-2.5 py-1 rounded-full',
        p.is_active
          ? 'bg-emerald-100 text-emerald-700'
          : 'bg-red-100 text-red-600',
      )}
    >
      {p.is_active ? t('Active') : t('Inactive')}
    </span>
  );
}

function ViewBtn({ p, onView }: { p: Property; onView: (p: Property) => void }) {
  return (
    <button
      onClick={() => onView(p)}
      title={t('View details')}
      className="p-1.5 rounded-lg text-brand-500 hover:text-brand-700 hover:bg-brand-50 transition-colors"
    >
      <EyeIcon className="w-4 h-4" />
    </button>
  );
}

function EditBtn({ p, onEdit }: { p: Property; onEdit: (p: Property) => void }) {
  return (
    <button
      onClick={() => onEdit(p)}
      title={t('Edit property')}
      className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors"
    >
      <PencilSquareIcon className="w-4 h-4" />
    </button>
  );
}

function BlockBtn({ p, onToggle }: { p: Property; onToggle: (p: Property) => void }) {
  return (
    <button
      onClick={() => onToggle(p)}
      title={p.is_active ? t('Block property') : t('Unblock property')}
      className={clsx(
        'p-1.5 rounded-lg transition-colors',
        p.is_active
          ? 'text-amber-500 hover:text-amber-700 hover:bg-amber-50'
          : 'text-amber-400 hover:text-amber-600 hover:bg-amber-50',
      )}
    >
      <NoSymbolIcon className="w-4 h-4" />
    </button>
  );
}

function DeleteBtn({ p, onDelete }: { p: Property; onDelete: (p: Property) => void }) {
  return (
    <button
      onClick={() => onDelete(p)}
      title={t('Delete property')}
      className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors"
    >
      <TrashIcon className="w-4 h-4" />
    </button>
  );
}

interface PaginationProps {
  total: number;
  safePage: number;
  perPage: number;
  totalPages: number;
  onPageChange: (pg: number) => void;
  onPerPageChange: (n: number) => void;
}
function Pagination({ total, safePage, perPage, totalPages, onPageChange, onPerPageChange }: PaginationProps) {
  if (total === 0) return null;
  const start = (safePage - 1) * perPage + 1;
  const end = Math.min(safePage * perPage, total);
  return (
    <div className="flex items-center justify-between flex-wrap gap-3 pt-2">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <span>{t('Rows per page:')}</span>
        <select
          value={perPage}
          onChange={(e) => onPerPageChange(Number(e.target.value))}
          className="border border-slate-200 rounded-lg px-2 py-1 text-sm text-slate-700 bg-white focus:outline-none focus:ring-2 focus:ring-brand-300"
        >
          {[5, 6, 10, 15, 20, 50].map((n) => (
            <option key={n} value={n}>{n}</option>
          ))}
        </select>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-sm text-slate-500">{t('{start}–{end} of {total}', { start, end, total })}</span>
        <div className="flex items-center gap-1">
          <button aria-label={t('Previous page')}
            onClick={() => onPageChange(Math.max(1, safePage - 1))}
            disabled={safePage === 1}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            <ChevronLeftIcon className="w-4 h-4" />
          </button>
          {Array.from({ length: totalPages }).map((_, i) => {
            const pg = i + 1;
            const near = pg === 1 || pg === totalPages || Math.abs(pg - safePage) <= 1;
            const gap = !near && (pg === 2 || pg === totalPages - 1);
            if (!near && !gap) return null;
            if (gap) return <span key={pg} className="px-1 text-slate-400 text-sm">…</span>;
            return (
              <button
                key={pg}
                onClick={() => onPageChange(pg)}
                className={clsx(
                  'w-8 h-8 rounded-lg text-sm font-semibold transition-colors',
                  pg === safePage
                    ? 'bg-brand-600 text-white shadow-sm'
                    : 'border border-slate-200 text-slate-600 hover:bg-slate-100',
                )}
              >
                {pg}
              </button>
            );
          })}
          <button aria-label={t('Next page')}
            onClick={() => onPageChange(Math.min(totalPages, safePage + 1))}
            disabled={safePage === totalPages}
            className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
          >
            <ChevronRightIcon className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Superadmin: full property manager ── */
/** System admin: every property; create / deactivate / delete are system-admin-only actions. */
function PropertiesManager() {
  const { can, actingProperty, refreshUser } = useAuth();
  const canEditSettings = can('property.settings');
  const [properties, setProperties] = useState<Property[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [ask, setAsk] = useState<CurrencyQuestion | null>(null);
  const [editingId, setEditingId] = useState<number | 'new' | null>(null);
  const [form, setForm] = useState<typeof EMPTY_FORM & { id?: number }>(EMPTY_FORM);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<Property | null>(null);
  const [viewingProp, setViewingProp] = useState<Property | null>(null);

  // View / pagination state
  const [viewMode, setViewMode] = useState<'card' | 'table'>('card');
  const [section, setSection] = useState<'properties' | 'buildings'>('properties');
  const [perPage, setPerPage] = useState(6);
  const [page, setPage] = useState(1);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3000);
  };

  const load = async () => {
    setLoading(true);
    try {
      // No X-Property-Id: list every property, whichever one is chosen.
      const r = await api.get<any>('/api/v1/properties/', { headers: { 'X-Property-Id': '' } });
      const list = Array.isArray(r.data) ? r.data : (r.data.results ?? []);
      setProperties(list);
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to load properties')), false);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);
  // Reset to page 1 when perPage or viewMode changes
  useEffect(() => { setPage(1); }, [perPage, viewMode]);

  const totalPages = Math.max(1, Math.ceil(properties.length / perPage));
  const safePage = Math.min(page, totalPages);
  const paginated = properties.slice((safePage - 1) * perPage, safePage * perPage);

  const openEdit = (p: Property) => { setForm({ ...p }); setEditingId(p.id); };
  const openNew  = () => { setForm({ ...EMPTY_FORM }); setEditingId('new'); };
  const closePanel = () => setEditingId(null);

  const handleSave = async (e?: React.FormEvent, confirmed?: string) => {
    e?.preventDefault();
    setSaving(true);
    setAsk(null);
    try {
      if (editingId === 'new') {
        await api.post('/api/v1/properties/', form);
        showToast(t('Property created successfully'));
      } else {
        await api.patch(`/api/v1/properties/${editingId}/`, confirmed ? { ...form, confirm_currency: confirmed } : form);
        showToast(t('Property updated successfully'));
        refreshUser();   // the currency or time zone may have changed
      }
      await load();
      closePanel();
    } catch (err) {
      const question = currencyQuestion(err);
      if (question) setAsk(question);
      else showToast(apiErrorMessage(err, t('Failed to save property')), false);
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (p: Property) => {
    try {
      await api.patch(`/api/v1/properties/${p.id}/`, { is_active: !p.is_active });
      showToast(p.is_active ? t('{name} deactivated', { name: p.name }) : t('{name} activated', { name: p.name }));
      await load();
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to update status')), false);
    }
  };

  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await api.delete(`/api/v1/properties/${deleteConfirm.id}/`);
      showToast(t('{name} deleted', { name: deleteConfirm.name }));
      setDeleteConfirm(null);
      await load();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, t('Failed to delete property')), false);
    }
  };

  const f = (key: keyof typeof form) => ({
    value: String(form[key] ?? ''),
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  const activeTab: 'card' | 'table' | 'buildings' = section === 'buildings' ? 'buildings' : viewMode;

  return (
    <>
      <Toast toast={toast} />
      <CurrencyDialog question={ask} busy={saving} onConfirm={() => handleSave(undefined, ask?.to)} onCancel={() => setAsk(null)} />
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={BuildingOfficeIcon}
          title={t('All Properties')}
          subtitle={(properties.length === 1 ? t('{count} property registered', { count: properties.length }) : t('{count} properties registered', { count: properties.length }))}
          actions={section === 'properties' && (
            <button onClick={openNew} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" />
              {t('Add Property')}
            </button>
          )}
        />

        {section === 'properties' && (
          <StatGrid cols={3}>
            <StatCard label={t('Total Properties')} value={properties.length} />
            <StatCard label={t('Active')} value={properties.filter(p => p.is_active).length} tone="green" />
            <StatCard label={t('Inactive')} value={properties.filter(p => !p.is_active).length} />
          </StatGrid>
        )}

        <Tabs
          active={activeTab}
          onChange={(k) => {
            if (k === 'buildings') { setSection('buildings'); return; }
            setSection('properties');
            setViewMode(k);
          }}
          tabs={[
            { key: 'card', label: t('Card View'), icon: Squares2X2Icon, count: properties.length },
            { key: 'table', label: t('Table View'), icon: TableCellsIcon },
            { key: 'buildings', label: t('Buildings & Floors'), icon: BuildingOffice2Icon },
          ]}
        />

        {/* Content */}
        {section === 'buildings' ? (
          <BuildingsFloors
            canManage={canEditSettings}
            assignedPropertyId={actingProperty?.id}
            properties={properties.map((p) => ({ id: p.id, name: p.name }))}
          />
        ) : loading ? (
          <LoadingState />
        ) : properties.length === 0 ? (
          <EmptyState icon={BuildingOfficeIcon} title={t('No properties yet')} text={t('Click “Add Property” to create the first one.')} />
        ) : viewMode === 'card' ? (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {paginated.map((p) => (
                <div key={p.id} className="bg-white rounded-2xl border border-slate-100 shadow-sm hover:shadow-md transition-shadow overflow-hidden">
                  <div className="flex items-start gap-3 p-4 pb-3">
                    <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center flex-shrink-0 shadow-sm">
                      <BuildingOfficeIcon className="w-5 h-5 text-white" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-bold text-slate-800 text-sm leading-tight">{p.name}</p>
                        <span className={clsx('flex-shrink-0 text-[10px] font-bold px-2 py-0.5 rounded-full', TYPE_COLORS[p.property_type] ?? 'bg-slate-100 text-slate-600')}>
                          {tCode(p.property_type)}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 mt-0.5 font-mono">{p.code}</p>
                    </div>
                  </div>
                  <div className="px-4 pb-3 space-y-1.5">
                    <div className="flex items-center gap-2 text-xs text-slate-500">
                      <MapPinIcon className="w-3.5 h-3.5 flex-shrink-0" />
                      <span className="truncate">{p.city}{p.country ? `, ${p.country}` : ''}</span>
                    </div>
                    {p.phone && (
                      <div className="flex items-center gap-2 text-xs text-slate-500">
                        <PhoneIcon className="w-3.5 h-3.5 flex-shrink-0" />
                        <span>{p.phone}</span>
                      </div>
                    )}
                    <div className="flex items-center gap-3 pt-1">
                      <span className="text-xs text-slate-500">{t('{total_rooms} rooms', { total_rooms: p.total_rooms })}</span>
                      <span className="text-xs text-slate-400">·</span>
                      <Stars rating={p.star_rating} />
                    </div>
                  </div>
                  <div className="flex items-center justify-between px-4 py-3 border-t border-slate-50 bg-slate-50/50">
                    <StatusBadge p={p} />
                    <div className="flex items-center gap-0.5">
                      <ViewBtn p={p} onView={setViewingProp} />
                      <EditBtn p={p} onEdit={openEdit} />
                      <BlockBtn p={p} onToggle={handleToggleActive} />
                      <DeleteBtn p={p} onDelete={setDeleteConfirm} />
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <Pagination total={properties.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        ) : (
          <>
            <TableCard>
              <table className="table-actions w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>{t('Property')}</th>
                    <th className={thClass}>{t('Code')}</th>
                    <th className={clsx(thClass, 'hidden sm:table-cell')}>{t('Type')}</th>
                    <th className={clsx(thClass, 'hidden md:table-cell')}>{t('Location')}</th>
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>{t('Rooms')}</th>
                    <th className={clsx(thClass, 'hidden lg:table-cell')}>{t('Rating')}</th>
                    <th className={thClass}>{t('Status')}</th>
                    <th className={clsx(thClass, 'text-right')}>{t('Action')}</th>
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {paginated.map((p) => (
                    <tr key={p.id} className={trClass}>
                      <td className={tdClass}>
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center flex-shrink-0">
                            <BuildingOfficeIcon className="w-4 h-4 text-white" />
                          </div>
                          <span className="font-semibold text-slate-800 whitespace-nowrap">{p.name}</span>
                        </div>
                      </td>
                      <td className={clsx(tdClass, 'font-mono text-xs text-slate-500')}>{p.code}</td>
                      <td className={clsx(tdClass, 'hidden sm:table-cell')}>
                        <span className={clsx('text-[10px] font-bold px-2 py-0.5 rounded-full', TYPE_COLORS[p.property_type] ?? 'bg-slate-100 text-slate-600')}>
                          {tCode(p.property_type)}
                        </span>
                      </td>
                      <td className={clsx(tdClass, 'text-slate-500 whitespace-nowrap hidden md:table-cell')}>
                        {p.city}{p.country ? `, ${p.country}` : ''}
                      </td>
                      <td className={clsx(tdClass, 'text-slate-600 hidden lg:table-cell')}>{p.total_rooms}</td>
                      <td className={clsx(tdClass, 'hidden lg:table-cell')}>
                        <Stars rating={p.star_rating} />
                      </td>
                      <td className={tdClass}>
                        <StatusBadge p={p} />
                      </td>
                      <td className={clsx(tdClass, 'text-right')}>
                        <div className="flex items-center justify-end gap-0.5">
                          <ViewBtn p={p} onView={setViewingProp} />
                          <EditBtn p={p} onEdit={openEdit} />
                          <BlockBtn p={p} onToggle={handleToggleActive} />
                          <DeleteBtn p={p} onDelete={setDeleteConfirm} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableCard>
            <Pagination total={properties.length} safePage={safePage} perPage={perPage} totalPages={totalPages} onPageChange={setPage} onPerPageChange={setPerPage} />
          </>
        )}
      </div>

      {/* Edit / New slide-over panel */}
      <SlideOver
        open={editingId !== null}
        onClose={closePanel}
        icon={BuildingOfficeIcon}
        title={editingId === 'new' ? t('Add New Property') : t('Edit Property')}
        subtitle={editingId === 'new' ? t('Fill in the details below') : t('Update property details')}
        onSubmit={handleSave}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editingId === 'new' ? t('Create Property') : t('Save Changes')} />}
      >
        <FormSection title={t('Basic Information')}>
          <div>
            <label className={labelClass}>{t('Property Name *')}</label>
            <input {...f('name')} required placeholder={t('Grand Plaza Hotel')} className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('Code *')}</label>
              <input {...f('code')} required placeholder="GPH" className={clsx(inputClass, 'uppercase')} />
            </div>
            <div>
              <label className={labelClass}>{t('Type')}</label>
              <select {...f('property_type')} className={inputClass}>
                {['HOTEL','RESORT','MOTEL','HOSTEL','APARTMENT','VILLA','GUESTHOUSE'].map((type) => (
                  <option key={type} value={type}>{tCode(type)}</option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className={labelClass}>{t('Address')}</label>
            <textarea {...f('address')} rows={2} placeholder={t('100 Grand Avenue')} className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('City')}</label>
              <input {...f('city')} placeholder={t('New York')} className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('State')}</label>
              <input {...f('state')} placeholder={t('NY')} className={inputClass} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('Country')}</label>
              <input {...f('country')} placeholder={t('US')} className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('Postal Code')}</label>
              <input {...f('postal_code')} placeholder="10001" className={inputClass} />
            </div>
          </div>
        </FormSection>

        <HotelPlace value={form.location} suggestion={form.location_suggestion} isNew={editingId === 'new'}
          saved={properties.find((p) => p.id === editingId)?.location} onChange={(location) => setForm((prev) => ({ ...prev, location }))} />

        <FormSection title={t('Contact')}>
          <div>
            <label className={labelClass}>{t('Phone')}</label>
            <input {...f('phone')} type="tel" placeholder="+1-555-000-0000" className={inputClass} />
          </div>
          <div>
            <label className={labelClass}>{t('Email')}</label>
            <input {...f('email')} type="email" placeholder="info@hotel.com" className={inputClass} />
          </div>
          <div>
            <label className={labelClass}>{t('Website')}</label>
            <input {...f('website')} type="url" placeholder="https://hotel.com" className={inputClass} />
          </div>
        </FormSection>

        <FormSection title={t('Tax Registration')}>
          <TaxNumbers place={form.location} field={f} />
          <p className="text-xs text-gray-500">{t(TAX_HINT)}</p>
        </FormSection>

        <FormSection title={t('Operational Settings')}>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('Check-in Time')}</label>
              <input {...f('check_in_time')} type="time" className={inputClass} />
            </div>
            <div>
              <label className={labelClass}>{t('Check-out Time')}</label>
              <input {...f('check_out_time')} type="time" className={inputClass} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>{t('Currency')}</label>
              <select {...f('currency')} className={inputClass}>
                {currencyChoices(form.currency).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <p className="mt-1 text-xs text-gray-500">{t(CURRENCY_HINT)}</p>
            </div>
            <div>
              <label className={labelClass}>{t('Star Rating')}</label>
              <select {...f('star_rating')} className={inputClass}>
                {[1,2,3,4,5].map((s) => <option key={s} value={s}>{s > 1 ? t('{count} Stars', { count: s }) : t('{count} Star', { count: s })}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className={labelClass} htmlFor="new-no-show">{t('No-show charge (%)')}</label>
            <input {...f('no_show_percent')} id="new-no-show" type="number" min="0" max="100" step="0.01" required className={inputClass} />
            <p className="mt-1 text-xs text-gray-500">{t(NO_SHOW_HINT)}</p>
          </div>
          <div>
            <label className={labelClass} htmlFor="new-property-timezone">{t('Time Zone')}</label>
            <select {...f('timezone')} id="new-property-timezone" className={inputClass}>
              {timeZoneChoices(form.timezone).map((z) => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
            </select>
            <p className="mt-1 text-xs text-gray-500">{t(TIME_ZONE_HINT)}</p>
          </div>
          <div className="flex items-center gap-2 pt-1">
            <input
              id="is_active"
              type="checkbox"
              checked={!!form.is_active}
              onChange={(e) => setForm((prev) => ({ ...prev, is_active: e.target.checked }))}
              className="w-4 h-4 rounded border-gray-300 text-brand-600 focus:ring-brand-400"
            />
            <label htmlFor="is_active" className="text-sm text-gray-700 font-medium select-none cursor-pointer">{t('Property is active')}</label>
          </div>
        </FormSection>
      </SlideOver>

      {/* View slide-over panel */}
      <SlideOver
        open={!!viewingProp}
        onClose={() => setViewingProp(null)}
        icon={BuildingOfficeIcon}
        title={viewingProp?.name ?? ''}
        subtitle={<span className="font-mono">{viewingProp?.code}</span>}
        footer={viewingProp && <>
          <button
            onClick={() => { setViewingProp(null); openEdit(viewingProp); }}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors"
          >
            <PencilSquareIcon className="w-4 h-4" />{' '}{t('Edit')}
          </button>
          <button onClick={() => setViewingProp(null)} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
            {t('Close')}
          </button>
        </>}
      >
        {viewingProp && <>
          <div className="flex items-center gap-2 flex-wrap">
            <span className={clsx('text-xs font-bold px-2.5 py-1 rounded-full', TYPE_COLORS[viewingProp.property_type] ?? 'bg-slate-100 text-slate-600')}>
              {tCode(viewingProp.property_type)}
            </span>
            <StatusBadge p={viewingProp} />
            <Stars rating={viewingProp.star_rating} />
          </div>

          {[
            { label: t('Basic'), rows: [
              [t('Name'), viewingProp.name],
              [t('Code'), viewingProp.code],
              [t('Total Rooms'), String(viewingProp.total_rooms)],
              [t('Currency'), viewingProp.currency],
              [t('Time Zone'), viewingProp.timezone],
            ]},
            { label: t('Location'), rows: [
              [t('Address'), viewingProp.address],
              [t('City'), viewingProp.city],
              [t('State'), viewingProp.state],
              [t('Country'), viewingProp.country],
              [t('Postal Code'), viewingProp.postal_code],
            ]},
            { label: t('Contact'), rows: [
              [t('Phone'), viewingProp.phone],
              [t('Email'), viewingProp.email],
              [t('Website'), viewingProp.website],
            ]},
            { label: t('Tax Registration'), rows: [
              [t('Where the hotel is'), placeName(viewingProp.location)],
              [tIn(viewingProp.location, 'TIN'), viewingProp.tax_id],
              [tIn(viewingProp.location, 'VRN'), viewingProp.vrn],
              [t('Another ZRA number'), viewingProp.location === 'ZANZIBAR' ? viewingProp.zra_number : ''],
            ]},
            { label: t('Operations'), rows: [
              [t('Check-in'), viewingProp.check_in_time],
              [t('Check-out'), viewingProp.check_out_time],
              [t('No-show charge'), `${Number(viewingProp.no_show_percent)}%`],
            ]},
          ].map(({ label, rows }) => {
            const filled = (rows as [string, string][]).filter(([, v]) => v);
            return filled.length ? <DetailSection key={label} title={label} rows={filled} /> : null;
          })}
          {viewingProp.location === 'ZANZIBAR' && <ZanzibarNotice />}
          <HotelTaxes key={`taxes-${viewingProp.id}`} propertyId={viewingProp.id} currency={viewingProp.currency} canManage={canEditSettings} />
          <ExchangeRate key={viewingProp.id} propertyId={viewingProp.id} canManage={canEditSettings} />
        </>}
      </SlideOver>

      {/* Delete confirmation modal */}
      <ConfirmDialog
        open={!!deleteConfirm}
        title={t('Delete Property')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <span className="font-semibold text-slate-700">{deleteConfirm?.name}</span> })}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </>
  );
}

/** One property (the user's own, or the one a system admin chose): property.view to see, property.settings to edit. */
function SinglePropertySettings() {
  const { can, actingProperty, refreshUser } = useAuth();
  const propertyId = actingProperty?.id;
  const [saving, setSaving] = useState(false);
  const [ask, setAsk] = useState<CurrencyQuestion | null>(null);
  const [property, setProperty] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [tab, setTab] = useState<'settings' | 'buildings'>('settings');
  const canManage = can('property.settings');

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3000);
  };

  useEffect(() => {
    if (!propertyId) return;
    api.get(`/api/v1/properties/${propertyId}/`)
      .then((r) => { setProperty(r.data); setForm(r.data); })
      .catch((err) => showToast(apiErrorMessage(err, t('Failed to load property')), false));
  }, [propertyId]);

  const f = (key: string) => ({
    value: form[key] ?? '',
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setForm((prev: any) => ({ ...prev, [key]: e.target.value })),
  });

  const handleSubmit = async (e?: React.FormEvent, confirmed?: string) => {
    e?.preventDefault();
    setSaving(true);
    setAsk(null);
    try {
      const saved = await api.patch(`/api/v1/properties/${property.id}/`, confirmed ? { ...form, confirm_currency: confirmed } : form);
      setProperty(saved.data);
      showToast(t('Settings saved successfully'));
      refreshUser();   // the currency or time zone may have changed
    } catch (err) {
      const question = currencyQuestion(err);
      if (question) setAsk(question);
      else showToast(apiErrorMessage(err, t('Failed to save settings')), false);
    } finally {
      setSaving(false);
    }
  };

  const cardClass = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-5';

  return (
    <>
      <Toast toast={toast} />
      <CurrencyDialog question={ask} busy={saving} onConfirm={() => handleSubmit(undefined, ask?.to)} onCancel={() => setAsk(null)} />
      <div className="p-5 lg:p-6 space-y-5">
        <PageHeader
          icon={BuildingOfficeIcon}
          title={t('Property Settings')}
          subtitle={`${actingProperty?.name ?? ''}${canManage ? '' : ` · ${t('view only')}`}`}
        />

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { key: 'settings', label: t('Settings'), icon: Cog6ToothIcon },
            { key: 'buildings', label: t('Buildings & Floors'), icon: BuildingOffice2Icon },
          ]}
        />

        {tab === 'buildings' ? (
          <BuildingsFloors canManage={canManage} assignedPropertyId={propertyId} />
        ) : !property ? (
          <LoadingState />
        ) : (
          <>
          <form onSubmit={handleSubmit}>
          <fieldset disabled={!canManage} className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
            {/* Left column — Basic + Contact */}
            <div className="lg:col-span-2 space-y-5">
              <div className={cardClass}>
                <FormSection title={t('Basic Information')}>
                  <div>
                    <label className={labelClass}>{t('Property Name *')}</label>
                    <input {...f('name')} required className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Address')}</label>
                    <textarea {...f('address')} rows={2} className={inputClass} />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className={labelClass}>{t('City')}</label>
                      <input {...f('city')} className={inputClass} />
                    </div>
                    <div>
                      <label className={labelClass}>{t('State')}</label>
                      <input {...f('state')} className={inputClass} />
                    </div>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className={labelClass}>{t('Country')}</label>
                      <input {...f('country')} className={inputClass} />
                    </div>
                    <div>
                      <label className={labelClass}>{t('Postal Code')}</label>
                      <input {...f('postal_code')} className={inputClass} />
                    </div>
                  </div>
                </FormSection>
              </div>

              <div className={cardClass}>
                <FormSection title={t('Contact Information')}>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className={labelClass}>{t('Phone')}</label>
                      <input {...f('phone')} type="tel" className={inputClass} />
                    </div>
                    <div>
                      <label className={labelClass}>{t('Email')}</label>
                      <input {...f('email')} type="email" className={inputClass} />
                    </div>
                  </div>
                  <div>
                    <label className={labelClass}>{t('Website')}</label>
                    <input {...f('website')} type="url" className={inputClass} />
                  </div>
                </FormSection>
              </div>

              <div className={cardClass}>
                <HotelPlace value={form.location ?? ''} suggestion={property.location_suggestion} saved={property.location}
                  onChange={(location) => setForm((prev: any) => ({ ...prev, location }))} />
              </div>

              <div className={cardClass}>
                <FormSection title={t('Tax Registration')}>
                  <TaxNumbers place={form.location} field={f} />
                  <p className="text-xs text-gray-500">{t(TAX_HINT)}</p>
                </FormSection>
              </div>
            </div>

            {/* Right column — Operational + Save */}
            <div className="space-y-5">
              <div className={cardClass}>
                <FormSection title={t('Operational Settings')}>
                  <div>
                    <label className={labelClass}>{t('Check-in Time')}</label>
                    <input {...f('check_in_time')} type="time" className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Check-out Time')}</label>
                    <input {...f('check_out_time')} type="time" className={inputClass} />
                  </div>
                  <div>
                    <label className={labelClass}>{t('Currency')}</label>
                    <select {...f('currency')} className={inputClass}>
                      {currencyChoices(form.currency).map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                    <p className="mt-1 text-xs text-gray-500">{t(CURRENCY_HINT)}</p>
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="property-no-show">{t('No-show charge (%)')}</label>
                    <input {...f('no_show_percent')} id="property-no-show" type="number" min="0" max="100" step="0.01" required className={inputClass} />
                    <p className="mt-1 text-xs text-gray-500">{t(NO_SHOW_HINT)}</p>
                  </div>
                  <div>
                    <label className={labelClass} htmlFor="property-timezone">{t('Time Zone')}</label>
                    <select {...f('timezone')} id="property-timezone" className={inputClass}>
                      {timeZoneChoices(form.timezone).map((z) => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
                    </select>
                    <p className="mt-1 text-xs text-gray-500">{t(TIME_ZONE_HINT)}</p>
                  </div>
                </FormSection>
              </div>

              {canManage && (
                <button type="submit" disabled={saving} className={clsx(btnPrimary, 'w-full')}>
                  {saving ? t('Saving…') : t('Save Settings')}
                </button>
              )}
            </div>
          </fieldset>
          </form>
          <div className={cardClass}>
            <HotelTaxes key={`${property.currency}${property.location}`} propertyId={property.id} currency={property.currency} canManage={canManage} />
          </div>
          <div className={cardClass}>
            {/* a rate belongs to the hotel's currency: load it again when that changes */}
            <ExchangeRate key={property.currency} propertyId={property.id} canManage={canManage} />
          </div>
          {can('loyalty.manage') && <div className={cardClass}><LoyaltyPointValue key={property.currency} /></div>}
          </>
        )}
      </div>
    </>
  );
}

/* ── Page entry point ── */
export default function PropertyPage() {
  const { isSystemAdmin: isSuperAdmin } = useAuth();

  return (
    <Layout>
      {isSuperAdmin ? <PropertiesManager /> : <SinglePropertySettings />}
    </Layout>
  );
}
