'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { useAuth } from '@/contexts/AuthContext';
import clsx from 'clsx';
import { GlobeAltIcon, PlusIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, Toast, btnPrimary, labelClass, inputClass,
} from '@/components/ui';

const CHANNEL_TYPES = [
  { value: 'OTA', label: 'Online Travel Agency (OTA)' },
  { value: 'GDS', label: 'Global Distribution System (GDS)' },
  { value: 'DIRECT', label: 'Direct Booking' },
];

const PRESET_CHANNELS = [
  'Booking.com', 'Expedia', 'Airbnb', 'Hotels.com',
  'Agoda', 'TripAdvisor', 'Google Hotel Ads', 'direct.com',
];

export default function ChannelManagerPage() {
  const { can, isSystemAdmin } = useAuth();
  const canManage = can('channels.manage');
  // New channel types (channels/channels/ POST) are system-wide: system admin only.
  const canAddChannel = isSystemAdmin;
  const [channels, setChannels] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  // Add Channel panel state
  const [showAddModal, setShowAddModal] = useState(false);
  const [addForm, setAddForm] = useState({ name: '', code: '', channel_type: 'OTA', commission_percent: '15' });
  const [saving, setSaving] = useState(false);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    loadChannels();
  }, []);

  const loadChannels = async () => {
    try {
      const response = await api.get('/api/v1/channels/property-channels/');
      setChannels(response.data.results || response.data);
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to load channels'), false);
    } finally {
      setLoading(false);
    }
  };

  const toggleChannel = async (channelId: number, isActive: boolean) => {
    try {
      await api.patch(`/api/v1/channels/property-channels/${channelId}/`, { is_active: !isActive });
      await loadChannels();
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to update channel'), false);
    }
  };

  const syncChannel = async (channelId: number) => {
    try {
      await api.post(`/api/v1/channels/property-channels/${channelId}/sync/`);
      showToast('Sync initiated successfully!');
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to sync channel'), false);
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!addForm.name || !addForm.code) return;
    setSaving(true);
    try {
      await api.post('/api/v1/channels/channels/', {
        name: addForm.name,
        code: addForm.code.toUpperCase(),
        channel_type: addForm.channel_type,
        commission_percent: parseFloat(addForm.commission_percent) || 0,
        is_active: true,
      });
      showToast(`Channel "${addForm.name}" added`);
      setAddForm({ name: '', code: '', channel_type: 'OTA', commission_percent: '15' });
      setShowAddModal(false);
      await loadChannels();
    } catch (e: any) {
      showToast(apiErrorMessage(e, 'Failed to add channel'), false);
    } finally {
      setSaving(false);
    }
  };

  const openAddWithPreset = (name: string) => {
    setAddForm(f => ({
      ...f,
      name,
      code: name.replace(/[^A-Z0-9]/gi, '').toUpperCase().slice(0, 10),
    }));
    setShowAddModal(true);
  };

  const getStatusBadge = (isActive: boolean, connected: boolean) => {
    if (!isActive) {
      return <span className="px-2.5 py-0.5 text-xs font-semibold rounded-full bg-slate-100 text-slate-600">Inactive</span>;
    }
    if (connected) {
      return <span className="px-2.5 py-0.5 text-xs font-semibold rounded-full bg-emerald-100 text-emerald-700">Connected</span>;
    }
    return <span className="px-2.5 py-0.5 text-xs font-semibold rounded-full bg-amber-100 text-amber-700">Disconnected</span>;
  };

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={GlobeAltIcon}
          title="Channel Manager"
          subtitle={`${channels.length} channel${channels.length !== 1 ? 's' : ''} configured`}
          actions={canAddChannel ? (
            <button onClick={() => setShowAddModal(true)} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> Add Channel
            </button>
          ) : undefined}
        />

        <StatGrid cols={3}>
          <StatCard label="Total Channels" value={channels.length} />
          <StatCard label="Active" value={channels.filter((c) => c.is_active).length} tone="green" />
          <StatCard label="Connected" value={channels.filter((c) => c.is_active && c.is_connected).length} tone="brand" />
        </StatGrid>

        {loading ? (
          <LoadingState />
        ) : channels.length === 0 ? (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm">
            <EmptyState icon={GlobeAltIcon} title="No channels configured" text={canAddChannel ? "Pick one of the available channels below to connect it." : undefined} />
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {channels.map((channel) => (
              <div key={channel.id} className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5 space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
                      <GlobeAltIcon className="w-5 h-5 text-brand-600" />
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-semibold text-slate-800 truncate">{channel.name}</h3>
                      <p className="text-xs text-slate-500">{channel.type}</p>
                    </div>
                  </div>
                  {getStatusBadge(channel.is_active, channel.is_connected)}
                </div>

                <dl className="bg-slate-50 rounded-xl divide-y divide-slate-100">
                  <div className="flex justify-between px-4 py-2.5 text-xs">
                    <dt className="text-slate-500">Reservations</dt>
                    <dd className="font-semibold text-slate-700">{channel.total_reservations || 0}</dd>
                  </div>
                  <div className="flex justify-between px-4 py-2.5 text-xs">
                    <dt className="text-slate-500">Last Sync</dt>
                    <dd className="font-semibold text-slate-700">
                      {channel.last_sync ? new Date(channel.last_sync).toLocaleString() : 'Never'}
                    </dd>
                  </div>
                  <div className="flex justify-between px-4 py-2.5 text-xs">
                    <dt className="text-slate-500">Commission</dt>
                    <dd className="font-semibold text-slate-700">{channel.commission_rate || 0}%</dd>
                  </div>
                </dl>

                {canManage && <div className="flex gap-2">
                  <button
                    onClick={() => syncChannel(channel.id)}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-sm font-semibold text-slate-600 border border-slate-200 hover:bg-slate-50 transition-colors"
                  >
                    <ArrowPathIcon className="w-4 h-4" /> Sync Now
                  </button>
                  <button
                    onClick={() => toggleChannel(channel.id, channel.is_active)}
                    className={clsx(
                      'flex-1 px-3 py-2 rounded-lg text-sm font-semibold border transition-colors',
                      channel.is_active
                        ? 'text-red-600 border-red-200 hover:bg-red-50'
                        : 'text-brand-600 border-brand-200 hover:bg-brand-50',
                    )}
                  >
                    {channel.is_active ? 'Disable' : 'Enable'}
                  </button>
                </div>}
              </div>
            ))}
          </div>
        )}

        {canAddChannel && <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Available Channels</p>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {PRESET_CHANNELS.map((name) => (
              <button
                key={name}
                onClick={() => openAddWithPreset(name)}
                className="p-4 border-2 border-dashed border-slate-200 rounded-xl hover:border-brand-500 hover:bg-brand-50 transition-colors text-center"
              >
                <div className="font-medium text-slate-700 text-sm">{name}</div>
                <div className="text-xs text-slate-400 mt-1">Click to connect</div>
              </button>
            ))}
          </div>
        </div>}
      </div>

      <SlideOver
        open={showAddModal}
        onClose={() => setShowAddModal(false)}
        icon={GlobeAltIcon}
        title="Add Channel"
        subtitle="Connect a new distribution channel"
        onSubmit={handleAddChannel}
        footer={<SlideOverActions onCancel={() => setShowAddModal(false)} saving={saving} saveLabel="Add Channel" savingLabel="Adding…" />}
      >
        <FormSection title="Channel Details">
          <div>
            <label className={labelClass}>Channel Name *</label>
            <input
              type="text"
              value={addForm.name}
              onChange={e => setAddForm(f => ({ ...f, name: e.target.value }))}
              placeholder="e.g., Booking.com"
              className={inputClass}
              required
            />
          </div>
          <div>
            <label className={labelClass}>Channel Code *</label>
            <input
              type="text"
              value={addForm.code}
              onChange={e => setAddForm(f => ({ ...f, code: e.target.value.toUpperCase() }))}
              placeholder="e.g., BOOKING"
              maxLength={20}
              className={`${inputClass} font-mono`}
              required
            />
          </div>
          <div>
            <label className={labelClass}>Channel Type</label>
            <select
              value={addForm.channel_type}
              onChange={e => setAddForm(f => ({ ...f, channel_type: e.target.value }))}
              className={inputClass}
            >
              {CHANNEL_TYPES.map(t => (
                <option key={t.value} value={t.value}>{t.label}</option>
              ))}
            </select>
          </div>
        </FormSection>
        <FormSection title="Commercials">
          <div>
            <label className={labelClass}>Commission %</label>
            <input
              type="number"
              min="0"
              max="100"
              step="0.1"
              value={addForm.commission_percent}
              onChange={e => setAddForm(f => ({ ...f, commission_percent: e.target.value }))}
              className={inputClass}
            />
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}
