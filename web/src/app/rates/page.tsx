'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { useAuth } from '@/contexts/AuthContext';
import {
  TagIcon, PlusIcon,
  PencilSquareIcon, TrashIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';

const EMPTY_FORM = { name: '', code: '', rate_type: 'BAR', description: '' };

export default function RatesPage() {
  const { can } = useAuth();
  // rates.manage: all plans + create / edit / delete. rates.view: the active plans, read only.
  const canManage = can('rates.manage');
  const [rates, setRates] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<number | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState<{ id: number; name: string } | null>(null);
  const [formData, setFormData] = useState(EMPTY_FORM);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    loadRates();
  }, []);

  const loadRates = async () => {
    try {
      const response = await api.get(canManage ? '/api/v1/rates/rate-plans/' : '/api/v1/rates/plans/active/');
      setRates(response.data.results || response.data);
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to load rate plans'), false);
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editing) {
        await api.patch(`/api/v1/rates/plans/${editing}/`, formData);
        showToast('Rate plan updated');
      } else {
        await api.post('/api/v1/rates/rate-plans/', formData);
        showToast('Rate plan created');
      }
      setFormData(EMPTY_FORM);
      setEditing(null);
      setPanelOpen(false);
      await loadRates();
    } catch (err) {
      showToast(apiErrorMessage(err, 'Failed to save rate plan'), false);
    }
  };

  const openNew = () => {
    setEditing(null);
    setFormData(EMPTY_FORM);
    setPanelOpen(true);
  };

  const handleEdit = (rate: any) => {
    setEditing(rate.id);
    setFormData({
      name: rate.name || '',
      code: rate.code || '',
      rate_type: rate.rate_type || 'BAR',
      description: rate.description || '',
    });
    setPanelOpen(true);
  };

  const closePanel = () => {
    setPanelOpen(false);
    setEditing(null);
    setFormData(EMPTY_FORM);
  };

  const handleDelete = async () => {
    if (!deleteConfirm) return;
    try {
      await api.delete(`/api/v1/rates/plans/${deleteConfirm.id}/`);
      showToast(`"${deleteConfirm.name}" deleted`);
      setDeleteConfirm(null);
      await loadRates();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, 'Failed to delete rate plan'), false);
    }
  };

  const typeCount = new Set(rates.map((r) => r.rate_type).filter(Boolean)).size;

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={TagIcon}
          title="Rate Management"
          subtitle={`${rates.length} rate plan${rates.length !== 1 ? 's' : ''}${canManage ? '' : ' · active plans, view only'}`}
          actions={canManage ? (
            <button onClick={openNew} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> New Rate Plan
            </button>
          ) : undefined}
        />

        <StatGrid cols={2}>
          <StatCard label="Rate Plans" value={rates.length} />
          <StatCard label="Rate Types" value={typeCount} tone="brand" />
        </StatGrid>

        {loading ? (
          <LoadingState />
        ) : rates.length === 0 ? (
          <EmptyState icon={TagIcon} title="No rates configured" />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>Name</th>
                  <th className={thClass}>Code</th>
                  <th className={thClass}>Type</th>
                  <th className={`${thClass} hidden md:table-cell`}>Description</th>
                  {canManage && <th className={`${thClass} !text-right`}>Actions</th>}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rates.map((rate) => (
                  <tr key={rate.id} className={trClass}>
                    <td className={`${tdClass} font-semibold text-slate-800`}>{rate.name}</td>
                    <td className={`${tdClass} text-xs text-slate-500 font-mono`}>{rate.code}</td>
                    <td className={`${tdClass} text-xs text-slate-600 capitalize`}>{rate.rate_type}</td>
                    <td className={`${tdClass} text-xs text-slate-500 hidden md:table-cell`}>{rate.description || '—'}</td>
                    {canManage && <td className={`${tdClass} text-right`}>
                      <div className="flex items-center justify-end gap-0.5">
                        <button
                          onClick={() => handleEdit(rate)}
                          className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors"
                          title="Edit"
                        >
                          <PencilSquareIcon className="w-4 h-4" />
                        </button>
                        <button
                          onClick={() => setDeleteConfirm({ id: rate.id, name: rate.name })}
                          className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors"
                          title="Delete"
                        >
                          <TrashIcon className="w-4 h-4" />
                        </button>
                      </div>
                    </td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}
      </div>

      <SlideOver
        open={panelOpen}
        onClose={closePanel}
        icon={TagIcon}
        title={editing ? 'Edit Rate' : 'Create New Rate'}
        subtitle={editing ? 'Update rate plan details' : 'Fill in the details below'}
        onSubmit={handleSave}
        footer={<SlideOverActions onCancel={closePanel} saveLabel={editing ? 'Update Rate' : 'Create Rate'} />}
      >
        <FormSection title="Rate Details">
          <div>
            <label className={labelClass}>Rate Name *</label>
            <input
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder="e.g., Weekend Rate"
              required
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>Code *</label>
            <input
              value={formData.code}
              onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
              placeholder="e.g., WKND-RATE"
              maxLength={20}
              required
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>Rate Type</label>
            <select
              value={formData.rate_type}
              onChange={(e) => setFormData({ ...formData, rate_type: e.target.value })}
              className={inputClass}
            >
              <option value="RACK">Rack Rate</option>
              <option value="BAR">Best Available Rate</option>
              <option value="CORPORATE">Corporate Rate</option>
              <option value="GOVERNMENT">Government Rate</option>
              <option value="AAA">AAA Rate</option>
              <option value="SENIOR">Senior Rate</option>
              <option value="PACKAGE">Package Rate</option>
              <option value="PROMOTIONAL">Promotional Rate</option>
              <option value="OTA">OTA Rate</option>
            </select>
          </div>
          <div>
            <label className={labelClass}>Description</label>
            <input
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              placeholder="Optional description"
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>

      <ConfirmDialog
        open={!!deleteConfirm}
        title="Delete Rate Plan"
        message={<>Are you sure you want to delete <span className="font-semibold text-slate-700">&quot;{deleteConfirm?.name}&quot;</span>? This cannot be undone.</>}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
