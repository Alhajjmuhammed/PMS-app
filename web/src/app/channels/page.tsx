'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import BookingSiteSetup from '@/components/BookingSiteSetup';
import api from '@/lib/api';
import { hotelTime } from '@/lib/dates';
import { apiErrorMessage } from '@/lib/apiErrors';
import { useAuth } from '@/contexts/AuthContext';
import clsx from 'clsx';
import { format } from 'date-fns';
import { GlobeAltIcon, PlusIcon, ArrowPathIcon } from '@heroicons/react/24/outline';
import {
  PageHeader, StatGrid, StatCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, Toast, TableCard, btnPrimary, labelClass, inputClass,
  thClass, stackCell, stackHead, stackRow, theadRowClass, tbodyClass, trClass, tdClass,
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

interface Connection {
  id: number;
  channel: number;
  channel_name: string;
  channel_type: string;
  property_code: string;
  is_active: boolean;
  last_sync: string | null;
  commission_percent: string;
  reservations_count: number;
  room_mappings_count: number;
  rate_mappings_count: number;
  sending_connected: boolean;
  incoming_ready: boolean;
  incoming_key_set: boolean;
}

interface SyncLog {
  id: number;
  channel_name: string;
  type_display: string;
  status: string;
  status_display: string;
  message: string;
  created_at: string;
}

const LOG_COLOURS: Record<string, string> = {
  success: 'bg-emerald-100 text-emerald-700',
  partial: 'bg-amber-100 text-amber-800',
  failed: 'bg-red-100 text-red-700',
};

export default function ChannelManagerPage() {
  const { can, isSystemAdmin, actingProperty } = useAuth();
  const canManage = can('channels.manage');
  // New channel TYPES (channels/channels/ POST) are system-wide: system admin only,
  // and labelled as such. Connecting a channel to this property: channels.manage.
  const canAddChannel = isSystemAdmin;
  const [showConnect, setShowConnect] = useState(false);
  const [channelTypes, setChannelTypes] = useState<any[]>([]);
  const [connectForm, setConnectForm] = useState({ channel: '', property_code: '' });
  const [channels, setChannels] = useState<Connection[]>([]);
  const [logs, setLogs] = useState<SyncLog[]>([]);
  const [needsAttention, setNeedsAttention] = useState(0);
  const [setup, setSetup] = useState<Connection | null>(null);
  const [syncing, setSyncing] = useState<number | null>(null);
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
    loadActivity();
  }, []);

  const loadActivity = async () => {
    try {
      const [log, board] = await Promise.all([
        api.get('/api/v1/channels/sync-logs/', { params: { page: 1, page_size: 15 } }),
        api.get('/api/v1/channels/dashboard/'),
      ]);
      setLogs(log.data.results ?? log.data);
      setNeedsAttention(board.data.needs_attention ?? 0);
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to load the activity'), false);
    }
  };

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
    setSyncing(channelId);
    try {
      const response = await api.post(`/api/v1/channels/property-channels/${channelId}/sync/`);
      showToast(response.data.message);
      await loadChannels();
    } catch (error) {
      showToast(apiErrorMessage(error, 'Rooms and prices were not sent'), false);
    } finally {
      setSyncing(null);
      loadActivity();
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
      showToast(`Channel type "${addForm.name}" created`);
      setAddForm({ name: '', code: '', channel_type: 'OTA', commission_percent: '15' });
      setShowAddModal(false);
      await loadChannels();
    } catch (e: any) {
      showToast(apiErrorMessage(e, 'Failed to add channel'), false);
    } finally {
      setSaving(false);
    }
  };

  const openConnect = async () => {
    setConnectForm({ channel: '', property_code: '' });
    setShowConnect(true);
    try {
      const r = await api.get('/api/v1/channels/channels/');
      const list = r.data?.results ?? r.data;
      setChannelTypes(Array.isArray(list) ? list : []);
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to load the channel list'), false);
    }
  };

  const handleConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!connectForm.channel || !connectForm.property_code) return;
    setSaving(true);
    try {
      await api.post('/api/v1/channels/property-channels/', {
        property: actingProperty?.id,
        channel: Number(connectForm.channel),
        property_code: connectForm.property_code,
      });
      showToast('Booking site added');
      setShowConnect(false);
      await loadChannels();
    } catch (error) {
      showToast(apiErrorMessage(error, 'Failed to add the booking site'), false);
    } finally {
      setSaving(false);
    }
  };

  const connectedIds = new Set(channels.map((c) => c.channel));
  const connectable = channelTypes.filter((c) => !connectedIds.has(c.id));

  const openAddWithPreset = (name: string) => {
    setAddForm(f => ({
      ...f,
      name,
      code: name.replace(/[^A-Z0-9]/gi, '').toUpperCase().slice(0, 10),
    }));
    setShowAddModal(true);
  };

  const badge = (text: string, colours: string) => (
    <span className={clsx('px-2.5 py-0.5 text-xs font-semibold rounded-full whitespace-nowrap', colours)}>{text}</span>
  );
  const notSent = channels.filter((c) => c.is_active && !c.sending_connected);
  const anySent = channels.some((c) => c.sending_connected);

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={GlobeAltIcon}
          title="Channel Manager"
          subtitle={`Booking sites of this property: ${channels.length}`}
          actions={(canManage || canAddChannel) ? (
            <div className="flex gap-2">
              {canManage && (
                <button onClick={openConnect} className={btnPrimary}>
                  <PlusIcon className="w-4 h-4" /> Add Booking Site
                </button>
              )}
              {canAddChannel && (
                <button onClick={() => setShowAddModal(true)} title="System admin: a channel type every property can connect"
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm font-semibold text-slate-600 border border-slate-200 hover:bg-slate-50">
                  <PlusIcon className="w-4 h-4" /> New channel type (all properties)
                </button>
              )}
            </div>
          ) : undefined}
        />

        {!loading && (notSent.length > 0 || channels.length === 0) && (
          <div role="note" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
            <p className="font-semibold">
              {anySent
                ? `Rooms and prices are NOT sent to: ${notSent.map((c) => c.channel_name).join(', ')}.`
                : 'Rooms and prices are NOT sent to booking sites.'}
            </p>
            <p className="mt-1">
              When a room is sold here or a price changes, staff must also change it by hand on each booking site
              (Booking.com, Expedia, Airbnb and others). Otherwise the same room can be sold twice. To have this done
              automatically, the hotel needs a contract with a channel manager company, which Easyfix then connects.
            </p>
          </div>
        )}

        <StatGrid cols={4}>
          <StatCard label="Booking sites" value={channels.length} />
          <StatCard label="Active" value={channels.filter((c) => c.is_active).length} tone="green" />
          <StatCard label="Get rooms and prices" value={channels.filter((c) => c.sending_connected).length} />
          <StatCard label="Need attention" value={needsAttention} tone={needsAttention ? 'red' : 'default'}
            hint={needsAttention ? 'Bookings from sites without a free room: see the activity below' : undefined} />
        </StatGrid>

        {loading ? (
          <LoadingState />
        ) : channels.length === 0 ? (
          <div className="bg-white rounded-2xl border border-slate-100 shadow-sm">
            <EmptyState icon={GlobeAltIcon} title="No booking sites added" text={canManage ? 'Use "Add Booking Site" to take bookings from a site into this system.' : undefined} />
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
                      <h3 className="break-words font-semibold text-slate-800">{channel.channel_name}</h3>
                      <p className="text-xs text-slate-500">{CHANNEL_TYPES.find((t) => t.value === channel.channel_type)?.label ?? channel.channel_type}</p>
                    </div>
                  </div>
                  {channel.is_active
                    ? badge('Active', 'bg-emerald-100 text-emerald-700')
                    : badge('Switched off', 'bg-slate-100 text-slate-600')}
                </div>

                <dl className="bg-slate-50 rounded-xl divide-y divide-slate-100">
                  {([
                    ['Rooms and prices', channel.sending_connected
                      ? (channel.last_sync ? `Last sent ${format(hotelTime(channel.last_sync), 'dd MMM yyyy, HH:mm')}` : 'Not sent yet')
                      : 'Not sent: change them by hand'],
                    ['Bookings from the site', !channel.is_active ? 'Switched off'
                      : channel.incoming_ready ? 'Can come in' : 'Cannot come in: no key set'],
                    ['Room types linked', channel.room_mappings_count],
                    ['Rate plans linked', channel.rate_mappings_count],
                    ['Bookings received', channel.reservations_count],
                    ['Commission', `${Number(channel.commission_percent) || 0}%`],
                  ] as [string, React.ReactNode][]).map(([label, value]) => (
                    <div key={label} className="flex justify-between gap-3 px-4 py-2.5 text-xs">
                      <dt className="text-slate-500">{label}</dt>
                      <dd className="text-right font-semibold text-slate-700">{value}</dd>
                    </div>
                  ))}
                </dl>

                {canManage && <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => setSetup(channel)}
                    className="flex-1 px-3 py-2 rounded-lg text-sm font-semibold text-brand-600 border border-brand-200 hover:bg-brand-50 transition-colors"
                  >
                    Set up
                  </button>
                  {channel.sending_connected && (
                    <button
                      onClick={() => syncChannel(channel.id)}
                      disabled={syncing !== null}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-sm font-semibold text-slate-600 border border-slate-200 hover:bg-slate-50 transition-colors disabled:opacity-60"
                    >
                      <ArrowPathIcon className="w-4 h-4" /> {syncing === channel.id ? 'Sending…' : 'Send now'}
                    </button>
                  )}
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

        {logs.length > 0 && (
          <TableCard>
            <table className="w-full text-sm">
              <thead className={stackHead}>
                <tr className={theadRowClass}>
                  <th className={thClass}>Date</th>
                  <th className={thClass}>Booking site</th>
                  <th className={thClass}>Result</th>
                  <th className={thClass}>What happened</th>
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {logs.map((log) => (
                  <tr key={log.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} whitespace-nowrap text-xs text-slate-600`}>{format(hotelTime(log.created_at), 'dd MMM yyyy, HH:mm')}</td>
                    <td className={`${tdClass} ${stackCell}`}>{log.channel_name}<span className="block text-xs text-slate-400">{log.type_display}</span></td>
                    <td className={`${tdClass} ${stackCell}`}>{badge(log.status_display, LOG_COLOURS[log.status] ?? 'bg-slate-100 text-slate-600')}</td>
                    <td className={`${tdClass} ${stackCell} text-xs text-slate-600`}>{log.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}

        {canAddChannel && <div className="bg-white rounded-2xl border border-slate-100 shadow-sm p-5">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-1">New channel type for all properties</p>
          <p className="text-xs text-slate-400 mb-3">System admin: creates a channel type every property can connect (it does not connect this property).</p>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {PRESET_CHANNELS.map((name) => (
              <button
                key={name}
                onClick={() => openAddWithPreset(name)}
                className="p-4 border-2 border-dashed border-slate-200 rounded-xl hover:border-brand-500 hover:bg-brand-50 transition-colors text-center"
              >
                <div className="font-medium text-slate-700 text-sm">{name}</div>
                <div className="text-xs text-slate-400 mt-1">Create channel type</div>
              </button>
            ))}
          </div>
        </div>}
      </div>

      {setup && <BookingSiteSetup site={setup} onClose={() => { setSetup(null); loadChannels(); }} />}

      <SlideOver
        open={showAddModal}
        onClose={() => setShowAddModal(false)}
        icon={GlobeAltIcon}
        title="New Channel Type"
        subtitle="System-wide: every property can then connect it"
        onSubmit={handleAddChannel}
        footer={<SlideOverActions onCancel={() => setShowAddModal(false)} saving={saving} saveLabel="Create Channel Type" savingLabel="Creating…" />}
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

      <SlideOver
        open={showConnect}
        onClose={() => setShowConnect(false)}
        icon={GlobeAltIcon}
        title="Add Booking Site"
        subtitle="Take bookings from this site into the system. Rooms and prices are not sent to it."
        onSubmit={handleConnect}
        footer={<SlideOverActions onCancel={() => setShowConnect(false)} saving={saving} saveLabel="Add" savingLabel="Adding…" />}
      >
        <FormSection title="Channel">
          <div>
            <label className={labelClass}>Channel *</label>
            <select required value={connectForm.channel}
              onChange={(e) => setConnectForm((f) => ({ ...f, channel: e.target.value }))} className={inputClass}>
              <option value="">— Choose a channel —</option>
              {connectable.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            {channelTypes.length > 0 && connectable.length === 0 && (
              <p className="mt-1 text-xs text-slate-500">Every available booking site is added already.</p>
            )}
          </div>
          <div>
            <label className={labelClass}>Property code on the channel *</label>
            <input type="text" required value={connectForm.property_code}
              onChange={(e) => setConnectForm((f) => ({ ...f, property_code: e.target.value }))}
              placeholder="Your hotel ID at the channel" className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>
    </Layout>
  );
}
