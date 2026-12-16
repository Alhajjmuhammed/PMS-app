'use client';

import { useEffect, useState } from 'react';
import { UserGroupIcon } from '@heroicons/react/24/outline';
import { FormSection, SlideOver, SlideOverActions, inputClass, labelClass } from '@/components/ui';
import { apiErrorMessage } from '@/lib/apiErrors';
import { groupService, type Group } from '@/lib/bookings';
import { toLocalDateString } from '@/lib/dates';
import { t } from '@/lib/i18n';
import { sendError, sendOnce } from '@/lib/requestKey';
import { roomTypeService } from '@/lib/services';

const textOf = (amount: string) => (Number(amount) > 0 ? String(Number(amount)) : '');

/** New group, or change one: its dates, and how many rooms of each type are kept for it. */
export default function GroupForm({ group, onClose, onSaved }: {
  group?: Group;
  onClose: () => void;
  onSaved: (group: Group) => void;
}) {
  const [form, setForm] = useState({
    name: group?.name ?? '',
    contact_name: group?.contact_name ?? '',
    contact_phone: group?.contact_phone ?? '',
    contact_email: group?.contact_email ?? '',
    check_in_date: group?.check_in_date ?? '',
    check_out_date: group?.check_out_date ?? '',
    cutoff_date: group?.cutoff_date ?? '',
    group_rate: textOf(group?.group_rate ?? ''),
    deposit_required: textOf(group?.deposit_required ?? ''),
    notes: group?.notes ?? '',
  });
  const [rooms, setRooms] = useState<Record<number, string>>(
    Object.fromEntries((group?.rooms ?? []).map((r) => [r.room_type, String(r.rooms)])));
  const [roomTypes, setRoomTypes] = useState<{ id: number; name: string; is_active?: boolean }[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    roomTypeService.getAll()
      .then((data: any) => setRoomTypes(data.results ?? data))
      .catch((err: unknown) => { setRoomTypes([]); setError(apiErrorMessage(err, t('The room types cannot be loaded.'))); });
  }, []);

  const set = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [e.target.name]: e.target.value }));
  const total = Object.values(rooms).reduce((sum, n) => sum + (parseInt(n) || 0), 0);
  const tentative = group?.status !== 'CONFIRMED';
  const keeps = total > 0 || (group?.rooms.length ?? 0) > 0;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.check_out_date <= form.check_in_date) { setError(t('Check-out must be after check-in.')); return; }
    if (!group && total === 0) { setError(t('Enter how many rooms to keep.')); return; }
    if (total > 0 && tentative && !form.cutoff_date) { setError(t('Enter the date until which the rooms are kept.')); return; }
    const body = {
      ...form,
      cutoff_date: form.cutoff_date || null,
      group_rate: form.group_rate || '0',
      deposit_required: form.deposit_required || '0',
      // a group from before rooms could be kept stays as it is until room types are chosen
      ...(keeps ? { rooms: Object.entries(rooms).map(([id, n]) => ({ room_type: Number(id), rooms: parseInt(n) || 0 })) } : {}),
    };
    setSaving(true);
    setError('');
    try {
      onSaved(group
        ? await groupService.update(group.id, body)
        : await sendOnce('group', (key) => groupService.create({ ...body, idempotency_key: key })));
    } catch (err) {
      setError(group ? apiErrorMessage(err, t('The group was not saved.')) : sendError(err, t('The group was not saved.')));
      setSaving(false);
    }
  };

  const today = toLocalDateString();
  return (
    <SlideOver open onClose={onClose} icon={UserGroupIcon} title={group ? t('Edit group') : t('New group')} subtitle={group?.code}
      onSubmit={save} footer={<SlideOverActions onCancel={onClose} saving={saving} saveLabel={group ? t('Save Changes') : t('Create group')} />}>
      {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</p>}
      <FormSection title={t('Group')}>
        <div>
          <label className={labelClass} htmlFor="group-name">{t('Name of the group')} <span className="text-red-500">*</span></label>
          <input id="group-name" name="name" required maxLength={200} value={form.name} onChange={set} className={inputClass} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className={labelClass} htmlFor="group-in">{t('Check-in')} <span className="text-red-500">*</span></label>
            <input id="group-in" type="date" name="check_in_date" required min={group ? undefined : today} value={form.check_in_date} onChange={set} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="group-out">{t('Check-out')} <span className="text-red-500">*</span></label>
            <input id="group-out" type="date" name="check_out_date" required min={form.check_in_date || today} value={form.check_out_date} onChange={set} className={inputClass} />
          </div>
        </div>
      </FormSection>

      <FormSection title={t('Rooms kept for the group')}>
        <p className="text-sm text-slate-500">{t('These rooms cannot be sold to others, here or on booking sites.')}</p>
        {roomTypes === null && <p className="text-sm text-slate-400">{t('Loading…')}</p>}
        {roomTypes?.filter((rt) => rt.is_active !== false || rooms[rt.id]).map((rt) => (
          <div key={rt.id} className="flex items-center justify-between gap-3">
            <label htmlFor={`keep-${rt.id}`} className="min-w-0 break-words text-sm font-medium text-gray-700">{rt.name}</label>
            <input id={`keep-${rt.id}`} type="number" min="0" max="1000" step="1" value={rooms[rt.id] ?? ''} placeholder="0"
              onChange={(e) => setRooms((now) => ({ ...now, [rt.id]: e.target.value }))}
              className="w-24 shrink-0 rounded-lg border border-gray-300 bg-white px-3 py-2 text-right text-sm focus:outline-none focus:ring-2 focus:ring-brand-400" />
          </div>
        ))}
        <div className="flex justify-between border-t border-slate-100 pt-2 text-sm font-bold text-slate-900"><span>{t('Rooms together')}</span><span>{total}</span></div>
        <div>
          <label className={labelClass} htmlFor="group-cutoff">
            {t('Keep the rooms until')} {tentative ? <span className="text-red-500">*</span> : <span className="font-normal text-gray-400">{t('(optional)')}</span>}
          </label>
          <input id="group-cutoff" type="date" name="cutoff_date" max={form.check_in_date || undefined} value={form.cutoff_date} onChange={set} className={inputClass} />
          <p className="mt-1 text-xs text-slate-500">
            {t('After this day, rooms that are not booked are free for others again.')}
            {tentative && ` ${t('A group that is not confirmed yet keeps its rooms too.')}`}
          </p>
        </div>
      </FormSection>

      <FormSection title={t('Price')}>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="group-rate">{t('Price per room and night')}</label>
            <input id="group-rate" type="number" name="group_rate" min="0" step="0.01" value={form.group_rate} onChange={set} placeholder={t("The hotel's price")} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="group-deposit">{t('Deposit asked')}</label>
            <input id="group-deposit" type="number" name="deposit_required" min="0" step="0.01" value={form.deposit_required} onChange={set} placeholder="0" className={inputClass} />
          </div>
        </div>
      </FormSection>

      <FormSection title={t('Contact')}>
        <div>
          <label className={labelClass} htmlFor="group-contact">{t('Contact person')} <span className="text-red-500">*</span></label>
          <input id="group-contact" name="contact_name" required maxLength={200} value={form.contact_name} onChange={set} className={inputClass} />
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="group-phone">{t('Phone')}</label>
            <input id="group-phone" name="contact_phone" maxLength={20} value={form.contact_phone} onChange={set} className={inputClass} />
          </div>
          <div>
            <label className={labelClass} htmlFor="group-email">{t('Email')}</label>
            <input id="group-email" type="email" name="contact_email" value={form.contact_email} onChange={set} className={inputClass} />
          </div>
        </div>
        <div>
          <label className={labelClass} htmlFor="group-notes">{t('Notes')}</label>
          <textarea id="group-notes" name="notes" rows={3} value={form.notes} onChange={set} className={inputClass} />
        </div>
      </FormSection>
    </SlideOver>
  );
}
