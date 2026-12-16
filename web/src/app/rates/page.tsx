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
import { msg, t, tCode } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

const RATE_TYPES: Record<string, string> = {
  RACK: msg('Rack Rate'), BAR: msg('Best Available Rate'), CORPORATE: msg('Corporate Rate'), GOVERNMENT: msg('Government Rate'),
  AAA: msg('AAA Rate'), SENIOR: msg('Senior Rate'), PACKAGE: msg('Package Rate'), PROMOTIONAL: msg('Promotional Rate'), OTA: msg('OTA Rate'),
};
const EMPTY_FORM = { name: '', code: '', rate_type: 'BAR', description: '' };

export default function RatesPage() {
  const { can } = useAuth();
  // rates.manage: all plans + create / edit / delete. rates.view: the active plans, read only.
  const canManage = can('rates.manage');
  const [rates, setRates] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<number | null>(null);
  const [panelOpen, setPanelOpen] = useState(false);
  const [saving, setSaving] = useState(false);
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
      showToast(apiErrorMessage(err, t('Failed to load rate plans')), false);
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await api.patch(`/api/v1/rates/plans/${editing}/`, formData);
        showToast(t('Rate plan updated'));
      } else {
        await api.post('/api/v1/rates/rate-plans/', formData);
        showToast(t('Rate plan created'));
      }
      setFormData(EMPTY_FORM);
      setEditing(null);
      setPanelOpen(false);
      await loadRates();
    } catch (err) {
      showToast(apiErrorMessage(err, t('Failed to save rate plan')), false);
    } finally {
      setSaving(false);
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
      showToast(t('{name} deleted', { name: deleteConfirm.name }));
      setDeleteConfirm(null);
      await loadRates();
    } catch (err) {
      setDeleteConfirm(null);
      showToast(apiErrorMessage(err, t('Failed to delete rate plan')), false);
    }
  };

  const typeCount = new Set(rates.map((r) => r.rate_type).filter(Boolean)).size;

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={TagIcon}
          title={t('Rate Management')}
          subtitle={`${rates.length === 1 ? t('1 rate plan') : t('{count} rate plans', { count: rates.length })}${canManage ? '' : ` · ${t('active plans, view only')}`}`}
          actions={canManage ? (
            <button onClick={openNew} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> {t('New Rate Plan')}
            </button>
          ) : undefined}
        />

        <StatGrid cols={2}>
          <StatCard label={t('Rate Plans')} value={rates.length} />
          <StatCard label={t('Rate Types')} value={typeCount} tone="brand" />
        </StatGrid>

        {loading ? (
          <LoadingState />
        ) : rates.length === 0 ? (
          <EmptyState icon={TagIcon} title={t('No rates configured')} />
        ) : (
          <TableCard>
            <table className="table-actions w-full text-sm">
              <thead>
                <tr className={theadRowClass}>
                  <th className={thClass}>{t('Name')}</th>
                  <th className={thClass}>{t('Code')}</th>
                  <th className={thClass}>{t('Type')}</th>
                  <th className={`${thClass} hidden md:table-cell`}>{t('Description')}</th>
                  {canManage && <th className={`${thClass} !text-right`}>{t('Actions')}</th>}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {rates.map((rate) => (
                  <tr key={rate.id} className={trClass}>
                    <td className={`${tdClass} font-semibold text-slate-800`}>{rate.name}</td>
                    <td className={`${tdClass} text-xs text-slate-500 font-mono`}>{rate.code}</td>
                    <td className={`${tdClass} text-xs text-slate-600`}>{t(RATE_TYPES[rate.rate_type] ?? tCode(rate.rate_type))}</td>
                    <td className={`${tdClass} text-xs text-slate-500 hidden md:table-cell`}>{rate.description || '—'}</td>
                    {canManage && <td className={`${tdClass} text-right`}>
                      <div className="flex items-center justify-end gap-0.5">
                        <button
                          onClick={() => handleEdit(rate)}
                          className="p-1.5 rounded-lg text-emerald-500 hover:text-emerald-700 hover:bg-emerald-50 transition-colors"
                          title={t('Edit')}
                        >
                          <PencilSquareIcon className="w-4 h-4" />
                        </button>
                        <button
                          onClick={() => setDeleteConfirm({ id: rate.id, name: rate.name })}
                          className="p-1.5 rounded-lg text-red-500 hover:text-red-700 hover:bg-red-50 transition-colors"
                          title={t('Delete')}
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
        title={editing ? t('Edit Rate') : t('Create New Rate')}
        subtitle={editing ? t('Update rate plan details') : t('Fill in the details below')}
        onSubmit={handleSave}
        footer={<SlideOverActions onCancel={closePanel} saving={saving} saveLabel={editing ? t('Update Rate') : t('Create Rate')} />}
      >
        <FormSection title={t('Rate Details')}>
          <div>
            <label className={labelClass}>{t('Rate Name *')}</label>
            <input
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              placeholder={t('e.g., Weekend Rate')}
              required
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>{t('Code *')}</label>
            <input
              value={formData.code}
              onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
              placeholder={t('e.g., WKND-RATE')}
              maxLength={20}
              required
              className={inputClass}
            />
          </div>
          <div>
            <label className={labelClass}>{t('Rate Type')}</label>
            <select
              value={formData.rate_type}
              onChange={(e) => setFormData({ ...formData, rate_type: e.target.value })}
              className={inputClass}
            >
              {Object.entries(RATE_TYPES).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          </div>
          <div>
            <label className={labelClass}>{t('Description')}</label>
            <input
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              placeholder={t('Optional description')}
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>

      <ConfirmDialog
        open={!!deleteConfirm}
        title={t('Delete Rate Plan')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <span className="font-semibold text-slate-700">{deleteConfirm?.name}</span> })}
        onConfirm={handleDelete}
        onCancel={() => setDeleteConfirm(null)}
      />
    </Layout>
  );
}
