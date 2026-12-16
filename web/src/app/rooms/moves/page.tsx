'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowsRightLeftIcon } from '@heroicons/react/24/outline';
import Layout from '@/components/Layout';
import { Move, movePrice } from '@/components/RoomMoves';
import {
  EmptyState, LoadingState, PageBody, PageHeader, TableCard, Toast, btnSecondary,
  stackCell, stackHead, stackRow, tbodyClass, tdClass, thClass, theadRowClass, trClass,
} from '@/components/ui';
import { usePermissions } from '@/contexts/AuthContext';
import api from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiErrors';
import { hotelTime, showDate } from '@/lib/dates';
import { t } from '@/lib/i18n';

const PAGE = 50;

export default function RoomMovesPage() {
  const { can } = usePermissions();
  const [moves, setMoves] = useState<Move[] | null>(null);
  const [more, setMore] = useState(0);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);

  const load = async (page: number) => {
    try {
      const { data } = await api.get('/api/v1/frontdesk/room-moves/', { params: { page, page_size: PAGE } });
      setMoves((now) => [...(page > 1 && now ? now : []), ...(data.results ?? data)]);
      setMore(data.next ? page + 1 : 0);
    } catch (err) {
      setMoves((now) => now ?? []);
      setToast({ msg: apiErrorMessage(err, t('The room moves could not be loaded.')), ok: false });
    }
  };
  useEffect(() => { load(1); }, []);

  return (
    <Layout>
      <PageBody>
        <Toast toast={toast} />
        <PageHeader icon={ArrowsRightLeftIcon} title={t('Room moves')} subtitle={t('Guests who changed rooms during their stay')}
          crumbs={[{ label: t('Rooms'), href: '/rooms' }]} />
        {!moves ? <LoadingState /> : moves.length === 0 ? (
          <EmptyState icon={ArrowsRightLeftIcon} title={t('No guest has changed rooms yet')}
            text={t('Open a booking of a guest who is in the hotel and press "Move room".')} />
        ) : (
          <TableCard>
            <table className="w-full text-sm">
              <thead className={stackHead}>
                <tr className={theadRowClass}>
                  {[t('When'), t('Guest'), t('Rooms'), t('Reason'), t('Price'), t('Moved by')].map((h) => <th key={h} className={thClass}>{h}</th>)}
                </tr>
              </thead>
              <tbody className={tbodyClass}>
                {moves.map((m) => (
                  <tr key={m.id} className={`${trClass} ${stackRow}`}>
                    <td className={`${tdClass} ${stackCell} whitespace-nowrap text-xs text-slate-500`}>{showDate(hotelTime(m.move_time), true)}</td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span className="block font-semibold text-slate-800">{m.guest_name}</span>
                      {can('reservations.view')
                        ? <Link href={`/reservations?view=${m.reservation}`} className="font-mono text-xs text-brand-700 hover:underline">{m.confirmation_number}</Link>
                        : <span className="font-mono text-xs text-slate-500">{m.confirmation_number}</span>}
                    </td>
                    <td className={`${tdClass} ${stackCell}`}>
                      <span className="block font-semibold text-slate-800">{m.from_room_number} → {m.to_room_number}</span>
                      <span className="text-xs text-slate-500">{m.from_room_type === m.to_room_type ? m.to_room_type : `${m.from_room_type} → ${m.to_room_type}`}</span>
                    </td>
                    <td className={`${tdClass} ${stackCell} text-slate-600`}>{m.reason}</td>
                    <td className={`${tdClass} ${stackCell} text-xs text-slate-600`}>{movePrice(m)}</td>
                    <td className={`${tdClass} ${stackCell} text-xs text-slate-500`}>{m.moved_by_name || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableCard>
        )}
        {more > 0 && <button type="button" onClick={() => load(more)} className={btnSecondary}>{t('Show more')}</button>}
      </PageBody>
    </Layout>
  );
}
