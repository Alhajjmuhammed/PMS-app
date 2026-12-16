'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import clsx from 'clsx';
import { parseISO } from 'date-fns';
import { MagnifyingGlassIcon, PlusIcon, UserGroupIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import GroupForm from '@/components/reservations/GroupForm';
import StatusBadge from '@/components/reservations/StatusBadge';
import {
  EmptyState, LoadingState, PageBody, PageHeader, StatCard, StatGrid, TableCard, Tabs, Toast, btnPrimary, inputClass,
  tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import { apiErrorMessage } from '@/lib/apiErrors';
import { HOLD_TEXT, groupService, type Group } from '@/lib/bookings';
import { showDate, toLocalDateString } from '@/lib/dates';
import { t } from '@/lib/i18n';

const left = (g: Group) => g.rooms.reduce((sum, r) => sum + r.left, 0);

export default function GroupsPage() {
  const router = useRouter();
  const { can } = usePermissions();
  const canCreate = can('reservations.create') && can('rooms.view');
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [tab, setTab] = useState<'coming' | 'past'>('coming');
  const [search, setSearch] = useState('');
  const [adding, setAdding] = useState(false);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = useCallback(async () => {
    try {
      setGroups(await groupService.list());
    } catch (err) {
      setGroups([]);
      setToast({ msg: apiErrorMessage(err, t('The groups cannot be loaded.')), ok: false });
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const today = toLocalDateString();
  const past = (g: Group) => g.status === 'CANCELLED' || g.check_out_date <= today;
  const coming = (groups ?? []).filter((g) => !past(g)).sort((a, b) => a.check_in_date.localeCompare(b.check_in_date));
  const old = (groups ?? []).filter(past);
  const wanted = search.trim().toLowerCase();
  const shown = (tab === 'coming' ? coming : old).filter((g) =>
    !wanted || [g.name, g.code, g.contact_name, g.contact_phone].some((x) => x?.toLowerCase().includes(wanted)));
  const newButton = canCreate && (
    <button onClick={() => setAdding(true)} className={btnPrimary}><PlusIcon className="h-4 w-4" /> {t('New group')}</button>
  );

  return (
    <Layout>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={UserGroupIcon} title={t('Groups')} crumbs={[{ label: t('Reservations'), href: '/reservations' }]}
          subtitle={t('Weddings, meetings and tours: keep rooms until they are booked')} actions={newButton} />
        {groups === null ? <LoadingState /> : (
          <>
            <StatGrid cols={3}>
              <StatCard label={t('Coming groups')} value={coming.length} />
              <StatCard label={t('Rooms still kept')} tone="brand" value={coming.reduce((sum, g) => sum + left(g), 0)} />
              <StatCard label={t('Rooms booked')} tone="green" value={coming.reduce((sum, g) => sum + g.rooms_picked_up, 0)} />
            </StatGrid>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Tabs active={tab} onChange={setTab} tabs={[
                { key: 'coming', label: t('Coming'), count: coming.length },
                { key: 'past', label: t('Past and cancelled'), count: old.length },
              ]} />
              <div className="relative w-full sm:w-72">
                <MagnifyingGlassIcon className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input value={search} onChange={(e) => setSearch(e.target.value)} aria-label={t('Search groups')}
                  placeholder={t('Name, code or contact')} className={clsx(inputClass, 'pl-9')} />
              </div>
            </div>
            <TableCard>
              {shown.length === 0 ? (
                wanted ? <EmptyState icon={UserGroupIcon} title={t('No group matches your search.')} />
                  : tab === 'past' ? <EmptyState icon={UserGroupIcon} title={t('No past groups.')} />
                    : <EmptyState icon={UserGroupIcon} title={t('No coming groups.')}
                        text={t('Make a group to keep rooms for a wedding, a meeting or a tour.')} action={newButton} />
              ) : (
                <>
                  <ul className="divide-y divide-slate-100 md:hidden">
                    {shown.map((g) => (
                      <li key={g.id}>
                        <Link href={`/reservations/groups/${g.id}`} className="block space-y-1 px-4 py-3 text-sm hover:bg-slate-50">
                          <span className="flex items-start justify-between gap-3">
                            <span className="min-w-0 break-words font-semibold text-brand-600">{g.name}</span><StatusBadge status={g.status} />
                          </span>
                          <span className="block text-slate-500">{showDate(parseISO(g.check_in_date))} – {showDate(parseISO(g.check_out_date))}</span>
                          <RoomsText group={g} />
                        </Link>
                      </li>
                    ))}
                  </ul>
                  <table className="hidden w-full text-sm md:table">
                    <thead>
                      <tr className={theadRowClass}>
                        <th className={thClass}>{t('Group')}</th><th className={thClass}>{t('Dates')}</th>
                        <th className={thClass}>{t('Rooms')}</th><th className={thClass}>{t('Status')}</th>
                      </tr>
                    </thead>
                    <tbody className={tbodyClass}>
                      {shown.map((g) => (
                        <tr key={g.id} className={clsx(trClass, 'cursor-pointer')} onClick={() => router.push(`/reservations/groups/${g.id}`)}>
                          <td className={tdClass}>
                            <Link href={`/reservations/groups/${g.id}`} onClick={(e) => e.stopPropagation()} className="font-semibold text-brand-600 hover:text-brand-700">{g.name}</Link>
                            <span className="block text-xs text-slate-400">{[g.code, g.contact_name].filter(Boolean).join(' · ')}</span>
                          </td>
                          <td className={clsx(tdClass, 'whitespace-nowrap text-slate-600')}>{showDate(parseISO(g.check_in_date))} – {showDate(parseISO(g.check_out_date))}</td>
                          <td className={tdClass}><RoomsText group={g} /></td>
                          <td className={tdClass}><StatusBadge status={g.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )}
            </TableCard>
          </>
        )}
      </PageBody>
      {adding && <GroupForm onClose={() => setAdding(false)} onSaved={(g) => router.push(`/reservations/groups/${g.id}`)} />}
    </Layout>
  );
}

/** "4 booked, 6 still kept until 3 Jan 2027", or why nothing is kept. */
function RoomsText({ group }: { group: Group }) {
  return (
    <span className="block">
      <span className="block text-slate-700">
        {group.hold_state === 'HOLDING'
          ? t('{booked} booked, {left} still kept', { booked: group.rooms_picked_up, left: left(group) })
          : t('{booked} of {wanted} booked', { booked: group.rooms_picked_up, wanted: group.rooms_blocked })}
      </span>
      <span className={clsx('block text-xs', group.hold_state === 'NO_ROOMS' ? 'text-amber-700' : 'text-slate-500')}>
        {group.hold_state === 'HOLDING'
          ? group.cutoff_date ? t('until {date}', { date: showDate(parseISO(group.cutoff_date)) }) : t('until the group leaves')
          : t(HOLD_TEXT[group.hold_state])}
      </span>
    </span>
  );
}
