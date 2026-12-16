'use client';

import { useEffect, useState } from 'react';
import { parseISO } from 'date-fns';
import { PlusIcon } from '@heroicons/react/24/outline';
import RoomLines, { EMPTY_ROOM, roomsBody, type RoomLine } from '@/components/reservations/RoomLines';
import { FormSection, SlideOver, SlideOverActions } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { bookingService, groupService, type Group, type RoomsMade } from '@/lib/bookings';
import { showDate, toLocalDateString } from '@/lib/dates';
import { msg, t } from '@/lib/i18n';
import { sendError, sendOnce } from '@/lib/requestKey';

/** Book more rooms with a reservation, on its dates; for a group from what it keeps, at its price. */
export default function AddRoomsPanel({ reservation, groupId, roomTypes, onClose, onDone }: {
  reservation: { id: number; confirmation_number: string; check_in_date: string; check_out_date: string };
  groupId?: number | null;
  roomTypes: { id: number; name: string }[];
  onClose: () => void;
  onDone: (made: RoomsMade) => void;
}) {
  const [rooms, setRooms] = useState<RoomLine[]>([{ ...EMPTY_ROOM }]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [group, setGroup] = useState<Group | null>(null);
  const [waiting, setWaiting] = useState(!!groupId);   // the price shown must be the one that is booked

  useEffect(() => {
    if (!groupId) return;
    groupService.get(groupId)
      .then((g) => setGroup(g.status === 'CANCELLED' ? null : g))
      .catch((err) => setError(apiErrorMessage(err, t('The group cannot be loaded.'))))
      .finally(() => setWaiting(false));
  }, [groupId]);

  // the guest is here already: the new room is from tonight on, as the server books it
  const today = toLocalDateString();
  const from = reservation.check_in_date < today ? today : reservation.check_in_date;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (rooms.some((r) => !r.room_type_id)) { setError(t('Please select a room type.')); return; }
    setSaving(true);
    setError('');
    try {
      onDone(await sendOnce(`more-rooms:${reservation.id}`, (key) =>
        bookingService.addRooms(reservation.id, { rooms: roomsBody(rooms), idempotency_key: key })));
    } catch (err) {
      setError(sendError(err, t('The room was not added.')));
      setSaving(false);
    }
  };

  return (
    <SlideOver open onClose={onClose} icon={PlusIcon} title={t('Add another room')} subtitle={reservation.confirmation_number}
      onSubmit={save} wide footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={t('Add')} savingLabel={t('Saving…')} />}>
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
      <p className="text-sm text-slate-600">
        {t(from === reservation.check_in_date ? msg('Same dates: {from} to {to}. Each room gets its own number, guest and bill.')
          : msg('From today, {from}, to {to}. Each room gets its own number, guest and bill.'), {
          from: showDate(parseISO(from)), to: showDate(parseISO(reservation.check_out_date)),
        })}
      </p>
      {group && (
        <p role="note" className="rounded-lg bg-brand-50 px-4 py-3 text-sm text-brand-800">
          {t('For the group {name}: the rooms are taken from those kept for it.', { name: group.name })}
        </p>
      )}
      {waiting ? <p className="text-sm text-slate-400">{t('Loading…')}</p> : (
        <FormSection title={t('Rooms')}>
          <RoomLines rooms={rooms} onChange={setRooms} roomTypes={roomTypes} detailed
            agreedRate={Number(group?.group_rate) > 0 ? group!.group_rate : undefined}
            checkIn={from} checkOut={reservation.check_out_date} />
        </FormSection>
      )}
    </SlideOver>
  );
}
