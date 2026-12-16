'use client';

import { useState } from 'react';
import { parseISO } from 'date-fns';
import { PlusIcon } from '@heroicons/react/24/outline';
import RoomLines, { EMPTY_ROOM, roomsBody, type RoomLine } from '@/components/reservations/RoomLines';
import { FormSection, SlideOver, SlideOverActions } from '@/components/ui';
import { bookingService, type RoomsMade } from '@/lib/bookings';
import { showDate } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { sendError, sendOnce } from '@/lib/requestKey';

/** Book more rooms with a reservation, on its dates. */
export default function AddRoomsPanel({ reservation, roomTypes, onClose, onDone }: {
  reservation: { id: number; confirmation_number: string; check_in_date: string; check_out_date: string };
  roomTypes: { id: number; name: string }[];
  onClose: () => void;
  onDone: (made: RoomsMade) => void;
}) {
  const [rooms, setRooms] = useState<RoomLine[]>([{ ...EMPTY_ROOM }]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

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
        {t('Same dates: {from} to {to}. Each room gets its own number, guest and bill.', {
          from: showDate(parseISO(reservation.check_in_date)), to: showDate(parseISO(reservation.check_out_date)),
        })}
      </p>
      <FormSection title={t('Rooms')}>
        <RoomLines rooms={rooms} onChange={setRooms} roomTypes={roomTypes} detailed
          checkIn={reservation.check_in_date} checkOut={reservation.check_out_date} />
      </FormSection>
    </SlideOver>
  );
}
