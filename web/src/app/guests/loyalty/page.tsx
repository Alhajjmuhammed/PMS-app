'use client';

import { useCallback, useEffect, useState } from 'react';
import { GiftIcon, MagnifyingGlassIcon, PencilSquareIcon, PlusIcon, TrashIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import GuestLoyalty, { showPoints } from '@/components/GuestLoyalty';
import {
  ConfirmDialog, EmptyState, FormSection, LoadingState, PageBody, PageHeader, SlideOver, SlideOverActions, StatCard,
  StatGrid, TableCard, Toast, btnPrimary, btnSecondary, inputClass, labelClass,
  stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { formatMoney, hasDecimals } from '@/lib/format';
import { t } from '@/lib/i18n';
import { tNodes } from '@/lib/i18nNodes';

interface Program {
  id: number; name: string; description: string; point_value: string | null; spend_per_point: string | null; is_active: boolean;
}
interface Level { id: number; program: number; name: string; min_points: number; benefits: string; discount_percentage: string }
interface Member { id: number; name: string; phone: string; loyalty_number: string; points: number; level: string }
interface Summary { members: number; points: number; worth: string | null; currency: string }

const BASE = '/api/v1/guests/loyalty';
const card = 'bg-white rounded-2xl border border-slate-100 shadow-sm p-5';
const PAGE = 50;
const EMPTY_PROGRAM = { name: '', description: '', spend_per_point: '', point_value: '', is_active: true };
const EMPTY_LEVEL = { name: '', min_points: '', discount_percentage: '', benefits: '' };
const rows = (data: any) => data.results ?? data;
const plain = (value: string | null) => (value ? String(Number(value)) : '');

/** How points are earned and used, in the hotel's own numbers. Also shown while a program is being made. */
function HowItWorks({ spend, worth, currency }: { spend: number; worth: number; currency: string }) {
  return (
    <ul className="list-disc space-y-1.5 pl-5 text-sm text-slate-600">
      <li>
        {spend > 0
          ? t('A guest who has joined gets 1 point for every {amount} paid on the bills of the stay, tax and restaurant included. The points come at check-out.', { amount: formatMoney(spend, currency) })
          : t('Stays give no points by themselves. Staff give points by hand on the page of the guest.')}
      </li>
      {spend > 0 && <li>{t('What is paid with points or vouchers, or by a company, gives no points. A payment after check-out gives none either.')}</li>}
      <li>
        {worth > 0
          ? t('1 point pays {amount} of a bill: 100 points pay {hundred}.', { amount: formatMoney(worth, currency), hundred: formatMoney(worth * 100, currency) })
          : t('Points cannot pay a bill: no value of a point is set.')}
      </li>
      {spend > 0 && worth > 0 && <li>{t('So a guest gets back {percent}% of what was paid.', { percent: (Math.round((worth / spend) * 1000) / 10).toLocaleString('en-US') })}</li>}
      <li>{t('The level of a guest follows the points the guest has now. Using points can lower it.')}</li>
      <li>{t('The discount of a level is a note for the staff: it is not taken off the bill by itself.')}</li>
    </ul>
  );
}

export default function LoyaltyPage() {
  const { can } = usePermissions();
  const canManage = can('loyalty.manage');
  const [programs, setPrograms] = useState<Program[] | null>(null);
  const [levels, setLevels] = useState<Level[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [found, setFound] = useState(0);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [member, setMember] = useState<Member | null>(null);
  const [program, setProgram] = useState<Program | 'new' | null>(null);
  const [form, setForm] = useState(EMPTY_PROGRAM);
  const [level, setLevel] = useState<{ program: number; row: Level | null } | null>(null);
  const [levelForm, setLevelForm] = useState(EMPTY_LEVEL);
  const [removing, setRemoving] = useState<{ url: string; name: string; what: 'program' | 'level' } | null>(null);
  const [switching, setSwitching] = useState<Program | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const say = (text: string, ok = true) => { setToast({ msg: text, ok }); setTimeout(() => setToast(null), 3500); };

  const loadPrograms = useCallback(async () => {
    try {
      const { data } = await api.get(canManage ? `${BASE}/programs/` : `${BASE}/programs/active/`);
      const list: Program[] = [...rows(data)].sort((a: Program, b: Program) => Number(b.is_active) - Number(a.is_active) || a.id - b.id);
      const each = await Promise.all(list.map((p) => api.get(`${BASE}/programs/${p.id}/tiers/`)));
      setLevels(each.flatMap((r) => rows(r.data)));
      setPrograms(list);
    } catch (err) {
      setPrograms((now) => now ?? []);
      say(apiErrorMessage(err, t('The loyalty program could not be loaded.')), false);
    }
  }, [canManage]);
  const loadMembers = useCallback(async (nr: number, words: string) => {
    try {
      const { data } = await api.get(`${BASE}/members/`, { params: { page: nr, page_size: PAGE, ...(words ? { search: words } : {}) } });
      setMembers(data.results);
      setFound(data.count);
      setSummary(data.summary);
      setPage(nr);
    } catch (err) {
      say(apiErrorMessage(err, t('The members could not be loaded.')), false);
    }
  }, []);
  useEffect(() => { loadPrograms(); loadMembers(1, ''); }, [loadPrograms, loadMembers]);

  const currency = summary?.currency ?? '';
  const step = currency && !hasDecimals(currency) ? '1' : '0.01';
  const active = programs?.find((p) => p.is_active) ?? null;

  const openProgram = (p: Program | 'new') => {
    setForm(p === 'new' ? { ...EMPTY_PROGRAM, is_active: !active } : {
      name: p.name, description: p.description ?? '', spend_per_point: plain(p.spend_per_point), point_value: plain(p.point_value), is_active: p.is_active,
    });
    setError('');
    setProgram(p);
  };
  const openLevel = (programId: number, row: Level | null) => {
    setLevelForm(row ? {
      name: row.name, min_points: String(row.min_points), discount_percentage: plain(row.discount_percentage), benefits: row.benefits ?? '',
    } : EMPTY_LEVEL);
    setError('');
    setLevel({ program: programId, row });
  };

  const save = async (call: () => Promise<unknown>, text: string, close: () => void) => {
    setSaving(true);
    setError('');
    try {
      await call();
      close();
      say(text);
      await Promise.all([loadPrograms(), loadMembers(page, search)]);
    } catch (err) {
      setError(apiErrorMessage(err, t('This was not saved.')));
    } finally {
      setSaving(false);
    }
  };
  const saveProgram = (e: React.FormEvent) => {
    e.preventDefault();
    const body = { ...form, spend_per_point: form.spend_per_point || null, point_value: form.point_value || null };
    save(() => (program === 'new' ? api.post(`${BASE}/programs/`, body) : api.patch(`${BASE}/programs/${(program as Program).id}/`, body)),
      t('Program saved'), () => setProgram(null));
  };
  const saveLevel = (e: React.FormEvent) => {
    e.preventDefault();
    if (!level) return;
    const body = { ...levelForm, discount_percentage: levelForm.discount_percentage || '0', program: level.program };
    save(() => (level.row ? api.patch(`${BASE}/tiers/${level.row.id}/`, body) : api.post(`${BASE}/tiers/`, body)),
      t('Level saved'), () => setLevel(null));
  };
  const confirmed = async (call: () => Promise<unknown>, text: string) => {
    setSaving(true);
    try {
      await call();
      say(text);
      await Promise.all([loadPrograms(), loadMembers(page, search)]);
    } catch (err) {
      say(apiErrorMessage(err, t('This was not saved.')), false);
    } finally {
      setSaving(false);
      setRemoving(null);
      setSwitching(null);
    }
  };

  const errorBox = error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>;
  const pages = Math.max(1, Math.ceil(found / PAGE));

  return (
    <Layout>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={GiftIcon} title={t('Loyalty program')} subtitle={t('Points for guests who come back')}
          crumbs={[{ label: t('Guests'), href: '/guests' }]}
          actions={canManage && programs && programs.length > 0 ? (
            <button type="button" onClick={() => openProgram('new')} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('New program')}</button>
          ) : undefined} />

        {!programs ? <LoadingState /> : <>
          <StatGrid cols={3}>
            <StatCard label={t('Members')} value={summary ? showPoints(summary.members) : '—'} tone="brand" />
            <StatCard label={t('Points of all guests')} value={summary ? showPoints(summary.points) : '—'} />
            <StatCard label={t('These points can pay')} value={summary?.worth ? formatMoney(summary.worth, currency) : '—'} tone="amber" />
          </StatGrid>

          {active && (
            <section className={card}>
              <h2 className="mb-3 font-semibold text-slate-800">{t('How {name} works', { name: active.name })}</h2>
              <HowItWorks spend={Number(active.spend_per_point ?? 0)} worth={Number(active.point_value ?? 0)} currency={currency} />
            </section>
          )}
          {programs.length === 0 && (
            <div className={card}>
              <EmptyState icon={GiftIcon} title={t('No loyalty program yet')}
                text={canManage ? t('Make one to thank guests who come back. You decide how points are earned and what they are worth.') : t('A manager can switch one on.')}
                action={canManage ? <button type="button" onClick={() => openProgram('new')} className={btnPrimary}><PlusIcon className="h-4 w-4" />{' '}{t('New program')}</button> : undefined} />
            </div>
          )}

          {programs.map((p) => {
            const own = levels.filter((x) => x.program === p.id).sort((a, b) => a.min_points - b.min_points);
            return (
              <section key={p.id} className={`${card} space-y-4`}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="flex flex-wrap items-center gap-2 font-semibold text-slate-800">
                      {p.name}
                      <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${p.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-600'}`}>{p.is_active ? t('On') : t('Off')}</span>
                    </h2>
                    {p.description && <p className="mt-1 text-sm text-slate-500">{p.description}</p>}
                    {!p.is_active && <p className="mt-1 text-sm text-slate-500">{t('While it is off, guests keep their points but get no new ones and cannot pay with them.')}</p>}
                  </div>
                  {canManage && (
                    <div className="flex flex-wrap gap-2">
                      <button type="button" onClick={() => openProgram(p)} className={btnSecondary}><PencilSquareIcon className="h-4 w-4" />{' '}{t('Edit')}</button>
                      <button type="button" onClick={() => setSwitching(p)} className={btnSecondary}>{p.is_active ? t('Switch off') : t('Switch on')}</button>
                      <button type="button" aria-label={t('Delete {name}', { name: p.name })} onClick={() => setRemoving({ url: `${BASE}/programs/${p.id}/`, name: p.name, what: 'program' })}
                        className="rounded-xl border border-red-200 px-3 py-2 text-red-600 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                    </div>
                  )}
                </div>
                <div>
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{t('Levels')}</p>
                  {own.length === 0 ? <p className="text-sm text-slate-500">{t('No levels. Points work without them.')}</p> : (
                    <ul className="divide-y divide-slate-100 rounded-xl bg-slate-50">
                      {own.map((x) => (
                        <li key={x.id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                          <div className="min-w-0">
                            <p className="font-semibold text-slate-700">{x.name} <span className="font-normal text-slate-500">· {t('from {points} points', { points: showPoints(x.min_points) })}</span></p>
                            <p className="text-xs text-slate-500">
                              {[Number(x.discount_percentage) > 0 ? t('{percent}% discount, given by hand', { percent: plain(x.discount_percentage) }) : '', x.benefits].filter(Boolean).join(' · ')}
                            </p>
                          </div>
                          {canManage && (
                            <div className="flex shrink-0 gap-1">
                              <button type="button" title={t('Edit')} onClick={() => openLevel(p.id, x)} className="rounded-lg p-1.5 text-emerald-600 hover:bg-emerald-50"><PencilSquareIcon className="h-4 w-4" /></button>
                              <button type="button" title={t('Delete')} onClick={() => setRemoving({ url: `${BASE}/tiers/${x.id}/`, name: x.name, what: 'level' })} className="rounded-lg p-1.5 text-red-500 hover:bg-red-50"><TrashIcon className="h-4 w-4" /></button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                  {canManage && <button type="button" onClick={() => openLevel(p.id, null)} className="mt-2 text-sm font-semibold text-brand-700 hover:underline">{t('Add a level')}</button>}
                </div>
              </section>
            );
          })}

          <section className="space-y-3">
            <h2 className="font-semibold text-slate-800">{t('Members')}</h2>
            <form data-filter className="flex gap-2" onSubmit={(e) => { e.preventDefault(); loadMembers(1, search.trim()); }}>
              <div className="relative flex-1">
                <MagnifyingGlassIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Name, phone or loyalty number')} aria-label={t('Search')}
                  className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-800 focus:outline-none focus:ring-2 focus:ring-brand-300" />
              </div>
              <button type="submit" className={btnSecondary}>{t('Search')}</button>
            </form>
            {members.length === 0 ? (
              <EmptyState icon={GiftIcon} title={search ? t('Nobody found') : t('No members yet')}
                text={search ? undefined : t('Open a guest on the Guests page and press "Join the program".')} />
            ) : (
              <TableCard>
                <table className="w-full text-sm">
                  <thead className={stackHead}><tr className={theadRowClass}>
                    {[t('Guest'), t('Loyalty number'), t('Level'), t('Points')].map((h) => <th key={h} className={thClass}>{h}</th>)}
                  </tr></thead>
                  <tbody className={tbodyClass}>
                    {members.map((m) => (
                      <tr key={m.id} className={`${trClass} ${stackRow} cursor-pointer`} onClick={() => setMember(m)}>
                        <td className={`${tdClass} ${stackCell}`}>
                          <button type="button" className="text-left font-semibold text-slate-800 hover:underline">{m.name}</button>
                          <span className="block text-xs text-slate-500">{m.phone}</span>
                        </td>
                        <td className={`${tdClass} ${stackCell} font-mono text-xs text-slate-600`}>{m.loyalty_number || t('not joined')}</td>
                        <td className={`${tdClass} ${stackCell} text-slate-600 ${m.level ? '' : 'max-sm:!hidden'}`}>{m.level || '—'}</td>
                        <td className={`${tdClass} ${stackCell} font-semibold text-slate-800`}>{t('{points} points', { points: showPoints(m.points) })}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableCard>
            )}
            {pages > 1 && (
              <div className="flex items-center justify-end gap-2 text-sm text-slate-600">
                <button type="button" disabled={page <= 1} onClick={() => loadMembers(page - 1, search.trim())} className={btnSecondary}>{t('Previous page')}</button>
                {t('Page {page} of {total}', { page, total: pages })}
                <button type="button" disabled={page >= pages} onClick={() => loadMembers(page + 1, search.trim())} className={btnSecondary}>{t('Next page')}</button>
              </div>
            )}
          </section>
        </>}
      </PageBody>

      <SlideOver open={!!member} onClose={() => setMember(null)} icon={GiftIcon} title={member?.name ?? ''} subtitle={member?.phone}>
        {member && <GuestLoyalty guestId={member.id} onChange={() => loadMembers(page, search.trim())} />}
      </SlideOver>

      <SlideOver open={!!program} onClose={() => setProgram(null)} icon={GiftIcon} title={program === 'new' ? t('New program') : t('Edit program')}
        onSubmit={saveProgram} footer={<SlideOverActions onCancel={() => setProgram(null)} saving={saving} saveLabel={t('Save program')} />}>
        {errorBox}
        <FormSection title={t('Program')}>
          <div>
            <label className={labelClass} htmlFor="program-name">{t('Name *')}</label>
            <input id="program-name" required maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="program-text">{t('Description')}</label>
            <input id="program-text" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className={inputClass} />
          </div>
        </FormSection>
        <FormSection title={t('Points')}>
          <div>
            <label className={labelClass} htmlFor="program-spend">{t('1 point for every … paid ({currency})', { currency })}</label>
            <input id="program-spend" type="number" min={step} step={step} value={form.spend_per_point} placeholder={t('Empty = points only by hand')}
              onChange={(e) => setForm({ ...form, spend_per_point: e.target.value })} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="program-worth">{t('1 point pays ({currency})', { currency })}</label>
            <input id="program-worth" type="number" min="0.01" step="0.01" value={form.point_value} placeholder={t('Empty = points cannot pay')}
              onChange={(e) => setForm({ ...form, point_value: e.target.value })} className={inputClass} />
          </div>
        </FormSection>
        <section className="rounded-xl bg-slate-50 p-4">
          <HowItWorks spend={Number(form.spend_per_point || 0)} worth={Number(form.point_value || 0)} currency={currency} />
        </section>
        {program !== 'new' && <p className="text-sm text-slate-500">{t('A change counts from now on. Points the guests already have stay the same.')}</p>}
        {program === 'new' && (
          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
            {t('Switch it on at once')}
          </label>
        )}
        {program === 'new' && active && <p className="text-sm text-slate-500">{t('{name} is on. Only one program can be on at a time.', { name: active.name })}</p>}
      </SlideOver>

      <SlideOver open={!!level} onClose={() => setLevel(null)} icon={GiftIcon} title={level?.row ? t('Edit level') : t('New level')}
        onSubmit={saveLevel} footer={<SlideOverActions onCancel={() => setLevel(null)} saving={saving} saveLabel={t('Save level')} />}>
        {errorBox}
        <FormSection title={t('Level')}>
          <div>
            <label className={labelClass} htmlFor="level-name">{t('Name *')}</label>
            <input id="level-name" required maxLength={50} value={levelForm.name} placeholder={t('e.g. Gold')} onChange={(e) => setLevelForm({ ...levelForm, name: e.target.value })} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="level-points">{t('From how many points *')}</label>
            <input id="level-points" type="number" required min={0} step={1} value={levelForm.min_points} onChange={(e) => setLevelForm({ ...levelForm, min_points: e.target.value })} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="level-discount">{t('Discount (%)')}</label>
            <input id="level-discount" type="number" min={0} max={100} step="0.01" value={levelForm.discount_percentage} onChange={(e) => setLevelForm({ ...levelForm, discount_percentage: e.target.value })} className={inputClass} />
            <p className="mt-1 text-xs text-slate-500">{t('A note for the staff: the discount is not taken off the bill by itself.')}</p>
          </div>
          <div>
            <label className={labelClass} htmlFor="level-benefits">{t('What these guests get')}</label>
            <textarea id="level-benefits" rows={3} value={levelForm.benefits} placeholder={t('e.g. Late check-out, free water')} onChange={(e) => setLevelForm({ ...levelForm, benefits: e.target.value })} className={inputClass} />
          </div>
        </FormSection>
      </SlideOver>

      <ConfirmDialog open={!!removing} busy={saving} title={removing?.what === 'level' ? t('Delete level') : t('Delete program')}
        message={tNodes('Delete {name}? This cannot be undone.', { name: <strong>{removing?.name}</strong> })}
        onConfirm={() => removing && confirmed(() => api.delete(removing.url), t('{name} deleted', { name: removing.name }))}
        onCancel={() => setRemoving(null)} />
      <ConfirmDialog open={!!switching} busy={saving} danger={false}
        title={switching?.is_active ? t('Switch {name} off?', { name: switching.name }) : t('Switch {name} on?', { name: switching?.name ?? '' })}
        message={switching?.is_active ? t('Guests keep their points, but get no new ones and cannot pay with them until it is on again.') : t('From now on guests who joined get points, and can pay with them if a point has a value.')}
        confirmLabel={switching?.is_active ? t('Switch off') : t('Switch on')}
        onConfirm={() => switching && confirmed(() => api.patch(`${BASE}/programs/${switching.id}/`, { is_active: !switching.is_active }), switching.is_active ? t('Program is off') : t('Program is on'))}
        onCancel={() => setSwitching(null)} />
    </Layout>
  );
}
