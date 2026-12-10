'use client';

/**
 * Buildings & Floors management (Property page tab).
 * Buildings: /api/v1/properties/buildings/   Floors: /api/v1/properties/floors/
 * Write actions need CanManageProperties (ADMIN / MANAGER / superuser).
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import clsx from 'clsx';
import {
  BuildingOffice2Icon,
  PlusIcon,
  PencilSquareIcon,
  TrashIcon,
  Square3Stack3DIcon,
  ChevronRightIcon,
} from '@heroicons/react/24/outline';
import { buildingService, floorService, Building, Floor } from '@/lib/services';
import {
  StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, btnSecondary, labelClass, inputClass,
  thClass, theadRowClass, tbodyClass, trClass, tdClass,
} from '@/components/ui';

interface PropertyOption { id: number; name: string }

const EMPTY_BUILDING = { property: '', name: '', code: '', floors: '1', description: '', is_active: true };
const EMPTY_FLOOR = { building: '', number: '', name: '', description: '' };

/** Flatten a DRF error payload into one readable line. */
function apiError(err: any, fallback: string): string {
  const data = err?.response?.data;
  if (!data) return err?.message || fallback;
  if (typeof data === 'string') return data.length < 300 ? data : fallback;
  const parts: string[] = [];
  const walk = (v: any, key?: string) => {
    if (v == null) return;
    if (Array.isArray(v)) { v.forEach((x) => walk(x, key)); return; }
    if (typeof v === 'object') { Object.entries(v).forEach(([k, x]) => walk(x, k)); return; }
    const label = key && !['detail', 'non_field_errors', 'error'].includes(key)
      ? `${key.charAt(0).toUpperCase()}${key.slice(1).replace(/_/g, ' ')}: `
      : '';
    parts.push(`${label}${String(v)}`);
  };
  walk(data);
  return parts.length ? parts.join(' ') : fallback;
}

/** Follow DRF page-number pagination until every row is loaded. */
async function fetchAllPages<T>(fetcher: (params: any) => Promise<any>, params: any = {}): Promise<T[]> {
  const out: T[] = [];
  for (let page = 1; page <= 50; page++) {
    const data = await fetcher({ ...params, page });
    if (Array.isArray(data)) return data as T[];
    out.push(...((data?.results ?? []) as T[]));
    if (!data?.next) break;
  }
  return out;
}

function ActiveBadge({ active }: { active: boolean }) {
  return (
    <span className={clsx(
      'text-xs font-semibold px-2.5 py-0.5 rounded-full',
      active ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600',
    )}>
      {active ? 'Active' : 'Inactive'}
    </span>
  );
}

export default function BuildingsFloors({
  canManage,
  assignedPropertyId,
  properties,
}: {
  canManage: boolean;
  /** When the user has an assigned property, buildings are created for it. */
  assignedPropertyId?: number;
  /** Property choices for a superuser without an assigned property. */
  properties?: PropertyOption[];
}) {
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [floors, setFloors] = useState<Floor[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const [buildingEditing, setBuildingEditing] = useState<number | 'new' | null>(null);
  const [buildingForm, setBuildingForm] = useState(EMPTY_BUILDING);
  const [floorEditing, setFloorEditing] = useState<number | 'new' | null>(null);
  const [floorForm, setFloorForm] = useState(EMPTY_FLOOR);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');

  const [deleteBuilding, setDeleteBuilding] = useState<Building | null>(null);
  const [deleteFloor, setDeleteFloor] = useState<Floor | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 4000);
  };

  const needsPropertySelect = !assignedPropertyId && (properties?.length ?? 0) > 0;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [b, f] = await Promise.all([
        fetchAllPages<Building>((p) => buildingService.getAll(p)),
        fetchAllPages<Floor>((p) => floorService.getAll(p)),
      ]);
      setBuildings(b);
      setFloors(f);
      setSelectedId((cur) => (cur && b.some((x) => x.id === cur) ? cur : b[0]?.id ?? null));
    } catch (err) {
      showToast(apiError(err, 'Failed to load buildings'), false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const floorsByBuilding = useMemo(() => {
    const m: Record<number, Floor[]> = {};
    floors.forEach((f) => { (m[f.building] ||= []).push(f); });
    Object.values(m).forEach((list) => list.sort((a, b) => a.number - b.number));
    return m;
  }, [floors]);

  const selected = buildings.find((b) => b.id === selectedId) ?? null;
  const selectedFloors = selected ? floorsByBuilding[selected.id] ?? [] : [];

  /* ── Building panel ── */
  const openNewBuilding = () => {
    setBuildingForm({
      ...EMPTY_BUILDING,
      property: needsPropertySelect && properties?.length === 1 ? String(properties[0].id) : '',
    });
    setFormError('');
    setBuildingEditing('new');
  };
  const openEditBuilding = (b: Building) => {
    setBuildingForm({
      property: String(b.property ?? ''),
      name: b.name,
      code: b.code,
      floors: String(b.floors ?? 1),
      description: b.description ?? '',
      is_active: b.is_active,
    });
    setFormError('');
    setBuildingEditing(b.id);
  };
  const closeBuilding = () => setBuildingEditing(null);

  const saveBuilding = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = buildingForm.name.trim();
    const code = buildingForm.code.trim().toUpperCase();
    const floorsNum = parseInt(buildingForm.floors, 10);
    if (name.length < 2) { setFormError('Building name must be at least 2 characters.'); return; }
    if (!code) { setFormError('Building code is required.'); return; }
    if (!Number.isFinite(floorsNum) || floorsNum < 1 || floorsNum > 200) {
      setFormError('Number of floors must be between 1 and 200.'); return;
    }
    const propertyId = assignedPropertyId ?? (buildingForm.property ? Number(buildingForm.property) : undefined);
    if (buildingEditing === 'new' && !propertyId) { setFormError('Please select a property.'); return; }

    const payload: Record<string, unknown> = {
      name, code, floors: floorsNum,
      description: buildingForm.description,
      is_active: buildingForm.is_active,
    };
    if (propertyId) payload.property = propertyId;

    setSaving(true);
    setFormError('');
    try {
      if (buildingEditing === 'new') {
        const created = await buildingService.create(payload);
        showToast(`Building ${name} created`);
        if (created?.id) setSelectedId(created.id);
      } else {
        await buildingService.update(buildingEditing as number, payload);
        showToast(`Building ${name} updated`);
      }
      closeBuilding();
      await load();
    } catch (err) {
      const msg = apiError(err, 'Failed to save building');
      setFormError(msg);
      showToast(msg, false);
    } finally {
      setSaving(false);
    }
  };

  /* ── Floor panel ── */
  const openNewFloor = (b?: Building | null) => {
    const target = b ?? selected;
    const existing = target ? floorsByBuilding[target.id] ?? [] : [];
    const next = existing.length ? Math.max(...existing.map((f) => f.number)) + 1 : 1;
    setFloorForm({ ...EMPTY_FLOOR, building: target ? String(target.id) : '', number: String(next) });
    setFormError('');
    setFloorEditing('new');
  };
  const openEditFloor = (f: Floor) => {
    setFloorForm({
      building: String(f.building),
      number: String(f.number),
      name: f.name ?? '',
      description: f.description ?? '',
    });
    setFormError('');
    setFloorEditing(f.id);
  };
  const closeFloor = () => setFloorEditing(null);

  const saveFloor = async (e: React.FormEvent) => {
    e.preventDefault();
    const number = parseInt(floorForm.number, 10);
    if (!floorForm.building) { setFormError('Please select a building.'); return; }
    if (!Number.isFinite(number) || number < -10 || number > 200) {
      setFormError('Floor number must be between -10 and 200.'); return;
    }
    const payload = {
      building: Number(floorForm.building),
      number,
      name: floorForm.name.trim(),
      description: floorForm.description,
    };
    setSaving(true);
    setFormError('');
    try {
      if (floorEditing === 'new') {
        await floorService.create(payload);
        showToast(`Floor ${number} added`);
      } else {
        await floorService.update(floorEditing as number, payload);
        showToast(`Floor ${number} updated`);
      }
      setSelectedId(payload.building);
      closeFloor();
      await load();
    } catch (err) {
      const msg = apiError(err, 'Failed to save floor');
      setFormError(msg);
      showToast(msg, false);
    } finally {
      setSaving(false);
    }
  };

  /* ── Deletes ── */
  const confirmDeleteBuilding = async () => {
    if (!deleteBuilding) return;
    setDeleting(true);
    try {
      await buildingService.delete(deleteBuilding.id);
      showToast(`Building ${deleteBuilding.name} deleted`);
      setDeleteBuilding(null);
      await load();
    } catch (err) {
      showToast(apiError(err, 'Failed to delete building'), false);
    } finally {
      setDeleting(false);
    }
  };

  const confirmDeleteFloor = async () => {
    if (!deleteFloor) return;
    setDeleting(true);
    try {
      await floorService.delete(deleteFloor.id);
      showToast(`Floor ${deleteFloor.number} deleted`);
      setDeleteFloor(null);
      await load();
    } catch (err) {
      showToast(apiError(err, 'Failed to delete floor'), false);
    } finally {
      setDeleting(false);
    }
  };

  const bf = (key: 'property' | 'name' | 'code' | 'floors' | 'description') => ({
    value: buildingForm[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setBuildingForm((prev) => ({ ...prev, [key]: e.target.value })),
  });
  const ff = (key: keyof typeof EMPTY_FLOOR) => ({
    value: floorForm[key],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
      setFloorForm((prev) => ({ ...prev, [key]: e.target.value })),
  });

  const showPropertyColumn = !assignedPropertyId && new Set(buildings.map((b) => b.property)).size > 1;

  return (
    <div className="space-y-5">
      <Toast toast={toast} />

      <StatGrid cols={3}>
        <StatCard label="Buildings" value={buildings.length} />
        <StatCard label="Active Buildings" value={buildings.filter((b) => b.is_active).length} tone="green" />
        <StatCard label="Floors Defined" value={floors.length} tone="brand" />
      </StatGrid>

      {loading ? (
        <LoadingState />
      ) : buildings.length === 0 ? (
        <TableCard>
          <EmptyState
            icon={BuildingOffice2Icon}
            title="No buildings yet"
            text={canManage
              ? 'Add a building first, then its floors. Floors are used when assigning rooms.'
              : 'No buildings have been set up for this property.'}
            action={canManage && (
              <button onClick={openNewBuilding} className={btnPrimary}>
                <PlusIcon className="w-4 h-4" /> Add Building
              </button>
            )}
          />
        </TableCard>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-5 gap-5 items-start">
          {/* Buildings */}
          <div className="xl:col-span-3 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold text-slate-800">Buildings</h2>
                <p className="text-xs text-slate-400">Select a building to manage its floors</p>
              </div>
              {canManage && (
                <button onClick={openNewBuilding} className={btnPrimary}>
                  <PlusIcon className="w-4 h-4" /> Add Building
                </button>
              )}
            </div>
            <TableCard>
              <table className="w-full text-sm">
                <thead>
                  <tr className={theadRowClass}>
                    <th className={thClass}>Building</th>
                    <th className={thClass}>Code</th>
                    {showPropertyColumn && <th className={clsx(thClass, 'hidden md:table-cell')}>Property</th>}
                    <th className={thClass}>Floors</th>
                    <th className={thClass}>Status</th>
                    {canManage && <th className={clsx(thClass, 'text-right')}>Actions</th>}
                  </tr>
                </thead>
                <tbody className={tbodyClass}>
                  {buildings.map((b) => {
                    const defined = floorsByBuilding[b.id]?.length ?? 0;
                    const isSel = b.id === selectedId;
                    return (
                      <tr key={b.id} onClick={() => setSelectedId(b.id)}
                        className={clsx(trClass, 'cursor-pointer', isSel && 'bg-brand-50/60 hover:bg-brand-50/80')}>
                        <td className={tdClass}>
                          <div className="flex items-center gap-2.5">
                            <div className={clsx(
                              'w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0',
                              isSel ? 'bg-gradient-to-br from-brand-500 to-brand-600' : 'bg-slate-100',
                            )}>
                              <BuildingOffice2Icon className={clsx('w-4 h-4', isSel ? 'text-white' : 'text-slate-500')} />
                            </div>
                            <span className="font-semibold text-slate-800">{b.name}</span>
                            {isSel && <ChevronRightIcon className="w-4 h-4 text-brand-500 hidden xl:block" />}
                          </div>
                        </td>
                        <td className={clsx(tdClass, 'font-mono text-xs text-slate-500')}>{b.code}</td>
                        {showPropertyColumn && (
                          <td className={clsx(tdClass, 'text-xs text-slate-500 hidden md:table-cell')}>{b.property_name ?? '—'}</td>
                        )}
                        <td className={clsx(tdClass, 'text-xs text-slate-600')}>
                          <span className="font-semibold">{defined}</span>
                          <span className="text-slate-400"> / {b.floors} planned</span>
                        </td>
                        <td className={tdClass}><ActiveBadge active={b.is_active} /></td>
                        {canManage && (
                          <td className={clsx(tdClass, 'text-right')}>
                            <div className="flex items-center justify-end gap-0.5" onClick={(e) => e.stopPropagation()}>
                              <button onClick={() => { setSelectedId(b.id); openNewFloor(b); }} title="Add floor"
                                className="p-1.5 rounded-lg text-brand-500 hover:text-brand-700 hover:bg-brand-50 transition-colors">
                                <PlusIcon className="w-4 h-4" />
                              </button>
                              <button onClick={() => openEditBuilding(b)} title="Edit building"
                                className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                                <PencilSquareIcon className="w-4 h-4" />
                              </button>
                              <button onClick={() => setDeleteBuilding(b)} title="Delete building"
                                className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors">
                                <TrashIcon className="w-4 h-4" />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </TableCard>
          </div>

          {/* Floors of the selected building */}
          <div className="xl:col-span-2 space-y-3">
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <h2 className="font-semibold text-slate-800 truncate">
                  {selected ? `Floors · ${selected.name}` : 'Floors'}
                </h2>
                <p className="text-xs text-slate-400">
                  {selected ? `${selectedFloors.length} of ${selected.floors} planned floor${selected.floors !== 1 ? 's' : ''} defined` : 'Select a building'}
                </p>
              </div>
              {canManage && selected && (
                <button onClick={() => openNewFloor(selected)} className={btnSecondary}>
                  <PlusIcon className="w-4 h-4" /> Add Floor
                </button>
              )}
            </div>
            <TableCard>
              {!selected ? (
                <EmptyState icon={Square3Stack3DIcon} title="No building selected" text="Pick a building to see its floors." />
              ) : selectedFloors.length === 0 ? (
                <EmptyState
                  icon={Square3Stack3DIcon}
                  title="No floors in this building"
                  text={canManage ? 'Add floors so rooms can be assigned to them.' : undefined}
                  action={canManage && (
                    <button onClick={() => openNewFloor(selected)} className={btnPrimary}>
                      <PlusIcon className="w-4 h-4" /> Add Floor
                    </button>
                  )}
                />
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className={theadRowClass}>
                      <th className={thClass}>No.</th>
                      <th className={thClass}>Name</th>
                      <th className={clsx(thClass, 'hidden sm:table-cell')}>Description</th>
                      {canManage && <th className={clsx(thClass, 'text-right')}>Actions</th>}
                    </tr>
                  </thead>
                  <tbody className={tbodyClass}>
                    {selectedFloors.map((f) => (
                      <tr key={f.id} className={trClass}>
                        <td className={tdClass}>
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center text-white font-bold text-xs">
                            {f.number}
                          </div>
                        </td>
                        <td className={clsx(tdClass, 'font-medium text-slate-800')}>{f.name || `Floor ${f.number}`}</td>
                        <td className={clsx(tdClass, 'text-xs text-slate-500 hidden sm:table-cell max-w-[220px] truncate')}>
                          {f.description || '—'}
                        </td>
                        {canManage && (
                          <td className={clsx(tdClass, 'text-right')}>
                            <div className="flex items-center justify-end gap-0.5">
                              <button onClick={() => openEditFloor(f)} title="Edit floor"
                                className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors">
                                <PencilSquareIcon className="w-4 h-4" />
                              </button>
                              <button onClick={() => setDeleteFloor(f)} title="Delete floor"
                                className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors">
                                <TrashIcon className="w-4 h-4" />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </TableCard>
          </div>
        </div>
      )}

      {/* ── Building slide-over ── */}
      <SlideOver
        open={buildingEditing !== null}
        onClose={closeBuilding}
        icon={BuildingOffice2Icon}
        title={buildingEditing === 'new' ? 'Add Building' : 'Edit Building'}
        subtitle={buildingEditing === 'new' ? 'Add a building, then define its floors' : 'Update building details'}
        onSubmit={saveBuilding}
        footer={<SlideOverActions onCancel={closeBuilding} saving={saving} saveLabel={buildingEditing === 'new' ? 'Create Building' : 'Save Changes'} />}
      >
        {formError && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">{formError}</div>
        )}
        <FormSection title="Building Details">
          {needsPropertySelect && (
            <div>
              <label className={labelClass}>Property *</label>
              <select {...bf('property')} required={buildingEditing === 'new'} className={inputClass}>
                <option value="">Select a property…</option>
                {properties!.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
          )}
          <div>
            <label className={labelClass}>Building Name *</label>
            <input {...bf('name')} required minLength={2} placeholder="Main Tower" className={inputClass} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Code *</label>
              <input {...bf('code')} required maxLength={20} placeholder="MT" className={clsx(inputClass, 'uppercase font-mono')} />
            </div>
            <div>
              <label className={labelClass}>Number of Floors *</label>
              <input {...bf('floors')} required type="number" min={1} max={200} className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass}>Description</label>
            <textarea {...bf('description')} rows={3} placeholder="Optional notes…" className={clsx(inputClass, 'resize-none')} />
          </div>
          <div className="flex items-center gap-2 pt-1">
            <input
              id="building_is_active"
              type="checkbox"
              checked={buildingForm.is_active}
              onChange={(e) => setBuildingForm((prev) => ({ ...prev, is_active: e.target.checked }))}
              className="w-4 h-4 rounded border-gray-300 text-brand-600 focus:ring-brand-400"
            />
            <label htmlFor="building_is_active" className="text-sm text-gray-700 font-medium select-none cursor-pointer">Building is active</label>
          </div>
        </FormSection>
      </SlideOver>

      {/* ── Floor slide-over ── */}
      <SlideOver
        open={floorEditing !== null}
        onClose={closeFloor}
        icon={Square3Stack3DIcon}
        title={floorEditing === 'new' ? 'Add Floor' : 'Edit Floor'}
        subtitle={buildings.find((b) => String(b.id) === floorForm.building)?.name ?? 'Floor details'}
        onSubmit={saveFloor}
        footer={<SlideOverActions onCancel={closeFloor} saving={saving} saveLabel={floorEditing === 'new' ? 'Add Floor' : 'Save Changes'} />}
      >
        {formError && (
          <div className="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-sm text-red-700">{formError}</div>
        )}
        <FormSection title="Floor Details">
          <div>
            <label className={labelClass}>Building *</label>
            <select {...ff('building')} required className={inputClass}>
              <option value="">Select a building…</option>
              {buildings.map((b) => <option key={b.id} value={b.id}>{b.name} ({b.code})</option>)}
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={labelClass}>Floor Number *</label>
              <input {...ff('number')} required type="number" min={-10} max={200} className={inputClass} />
              <p className="mt-1 text-xs text-gray-400">Use 0 for ground, negatives for basements.</p>
            </div>
            <div>
              <label className={labelClass}>Name</label>
              <input {...ff('name')} maxLength={50} placeholder="e.g. Lobby" className={inputClass} />
            </div>
          </div>
          <div>
            <label className={labelClass}>Description</label>
            <textarea {...ff('description')} rows={3} placeholder="Optional notes…" className={clsx(inputClass, 'resize-none')} />
          </div>
        </FormSection>
      </SlideOver>

      <ConfirmDialog
        open={!!deleteBuilding}
        title="Delete Building"
        busy={deleting}
        message={<>Delete <span className="font-semibold text-slate-700">{deleteBuilding?.name}</span> and all of its floors? Rooms on those floors will be left without a floor. This cannot be undone.</>}
        onConfirm={confirmDeleteBuilding}
        onCancel={() => setDeleteBuilding(null)}
      />
      <ConfirmDialog
        open={!!deleteFloor}
        title="Delete Floor"
        busy={deleting}
        message={<>Delete <span className="font-semibold text-slate-700">Floor {deleteFloor?.number}{deleteFloor?.name ? ` (${deleteFloor.name})` : ''}</span>? Rooms on this floor will be left without a floor.</>}
        onConfirm={confirmDeleteFloor}
        onCancel={() => setDeleteFloor(null)}
      />
    </div>
  );
}
