'use client';

import { useEffect, useState } from 'react';
import Layout from '@/components/Layout';
import api from '@/lib/api';
import { apiErrorMessage, isForbiddenError } from '@/lib/apiErrors';
import { useAuth } from '@/contexts/AuthContext';
import {
  TagIcon, PlusIcon, CalendarDaysIcon, CalendarIcon, BanknotesIcon, SunIcon,
  PencilSquareIcon, TrashIcon,
} from '@heroicons/react/24/outline';
import {
  PageHeader, Tabs, TableCard, LoadingState, EmptyState,
  SlideOver, SlideOverActions, FormSection, ConfirmDialog, Toast,
  btnPrimary, thClass, theadRowClass, tbodyClass, trClass, tdClass, labelClass, inputClass,
} from '@/components/ui';
import { formatMoney, hasDecimals } from '@/lib/format';
import { deniedLookupMessage } from '@/lib/objectRules';
import { msg, t, tCode } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';
import DayPrices from './DayPrices';
import PriceCalendar from './PriceCalendar';
import SeasonPrices from './SeasonPrices';
import Seasons from './Seasons';
import { RoomType, Season, bySeasonRank } from './shared';

type Tab = 'calendar' | 'seasons' | 'prices' | 'days' | 'plans';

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

  const [tab, setTab] = useState<Tab>('calendar');
  const [roomTypes, setRoomTypes] = useState<RoomType[] | null>(null);
  const [typesDenied, setTypesDenied] = useState(false);
  const [seasons, setSeasons] = useState<Season[]>([]);
  const [season, setSeason] = useState('');
  const [day, setDay] = useState<{ type: number; day: string } | null>(null);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  useEffect(() => {
    loadRates();
    api.get('/api/v1/rooms/types/', { params: { page_size: 500 } })
      .then((r) => setRoomTypes((r.data.results ?? r.data).filter((x: RoomType) => x.is_active !== false)))
      .catch((err) => {
        setRoomTypes([]);
        if (isForbiddenError(err)) setTypesDenied(true);
        else showToast(apiErrorMessage(err, t('The room types could not be loaded.')), false);
      });
    if (canManage) loadSeasons();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadSeasons = async () => {
    try {
      const { data } = await api.get('/api/v1/rates/seasons/', { params: { all: 1, page_size: 500 } });
      setSeasons([...(data.results ?? data)].sort((a: Season, b: Season) => a.start_date.localeCompare(b.start_date) || bySeasonRank(a, b)));
    } catch (err) {
      showToast(apiErrorMessage(err, t('The seasons could not be loaded.')), false);
    }
  };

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

  // "TZS" of the hotel: the code formatMoney writes in front of an amount
  const currency = formatMoney(0).split('\u00a0')[0];
  const step = hasDecimals(currency) ? '0.01' : '1';
  const usable = rates.filter((r) => r.is_active !== false);
  const tabs: { key: Tab; label: string; icon: typeof TagIcon }[] = [
    { key: 'calendar', label: t('What a night costs'), icon: CalendarDaysIcon },
    ...(canManage ? [
      { key: 'seasons' as const, label: t('Seasons'), icon: SunIcon },
      { key: 'prices' as const, label: t('Prices'), icon: BanknotesIcon },
      { key: 'days' as const, label: t('Single days'), icon: CalendarIcon },
    ] : []),
    { key: 'plans', label: t('Rate Plans'), icon: TagIcon },
  ];

  return (
    <Layout>
      <div className="p-5 lg:p-6 space-y-5">
        <Toast toast={toast} />

        <PageHeader
          icon={TagIcon}
          title={t('Rate Management')}
          subtitle={`${rates.length === 1 ? t('1 rate plan') : t('{count} rate plans', { count: rates.length })}${canManage ? '' : ` · ${t('active plans, view only')}`}`}
          actions={canManage && tab === 'plans' ? (
            <button onClick={openNew} className={btnPrimary}>
              <PlusIcon className="w-4 h-4" /> {t('New Rate Plan')}
            </button>
          ) : undefined}
        />

        <Tabs tabs={tabs} active={tab} onChange={setTab} />

        {tab !== 'plans' && typesDenied && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">{deniedLookupMessage(['room types'])}</p>
        )}
        {tab !== 'plans' && (!roomTypes || loading) && <LoadingState />}
        {roomTypes && !loading && !typesDenied && <>
          {tab === 'calendar' && (
            <PriceCalendar roomTypes={roomTypes} plans={usable}
              onDay={canManage ? (type, date) => { setDay({ type, day: date }); setTab('days'); } : undefined} />
          )}
          {tab === 'seasons' && (
            <Seasons seasons={seasons} onChange={loadSeasons} say={showToast} onPrices={(id) => { setSeason(String(id)); setTab('prices'); }} />
          )}
          {tab === 'prices' && (
            <SeasonPrices plans={rates} roomTypes={roomTypes} seasons={seasons} season={season} onSeason={setSeason}
              onNewPlan={() => { setTab('plans'); openNew(); }} currency={currency} step={step} say={showToast} />
          )}
          {tab === 'days' && (
            <DayPrices plans={usable} roomTypes={roomTypes} start={day} onStarted={() => setDay(null)} currency={currency} step={step} say={showToast} />
          )}
        </>}

        {tab === 'plans' && (loading ? (
          <LoadingState />
        ) : rates.length === 0 ? (
          <EmptyState icon={TagIcon} title={t('No rates configured')} text={t('Until there is a plan, every night costs the price of the room type.')} />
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
        ))}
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
