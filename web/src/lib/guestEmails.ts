/** Emails to guests about their booking (apps/notifications/guest_email.py on the server). */
import api from './api';
import type { Language } from './i18n';

const BASE = '/api/v1/notifications/';

export interface GuestEmailSettings {
  on_confirmed: boolean;
  on_changed: boolean;
  on_cancelled: boolean;
  reminder: boolean;
  channel_guests: boolean;
  /** for guests without a language of their own */
  language: Language;
  email_ready: boolean;
  email_problem: string;
  reply_to: string;
}

export type GuestEmailSwitch = 'on_confirmed' | 'on_changed' | 'on_cancelled' | 'reminder' | 'channel_guests';

export interface GuestEmail {
  id: number;
  kind: string;
  kind_display: string;
  status: string;
  status_display: string;
  to_email: string;
  error_message: string;
  requested_by_name?: string | null;
  related_object_id?: number | null;
  /** 'booking': one email for all rooms of a booking. */
  related_object_type?: string;
  created_at: string;
  sent_at: string | null;
}

export interface ReservationEmails {
  email_ready: boolean;
  email_problem: string;
  address: string;
  emails: GuestEmail[];
}

export const guestEmailService = {
  settings: async () => (await api.get<GuestEmailSettings>(`${BASE}guest-emails/settings/`)).data,
  saveSettings: async (data: Partial<Pick<GuestEmailSettings, GuestEmailSwitch | 'language'>>) =>
    (await api.patch<GuestEmailSettings>(`${BASE}guest-emails/settings/`, data)).data,
  forReservation: async (id: number) =>
    (await api.get<ReservationEmails>(`${BASE}guest-emails/reservations/${id}/`, { quiet: true })).data,
  sendAgain: async (id: number) => (await api.post(`${BASE}guest-emails/reservations/${id}/`)).data,
  log: async (page: number) =>
    (await api.get<{ count: number; next: string | null; results: GuestEmail[] }>(`${BASE}emails/`, {
      params: { page, page_size: 25, related_object_type__in: 'reservation,booking' },
    })).data,
};

/** Colour of a status in the log: green only for an email that was really handed over. */
export function emailStatusClass(status: string): string {
  if (status === 'SENT' || status === 'DELIVERED') return 'bg-emerald-100 text-emerald-700';
  if (status === 'FAILED' || status === 'BOUNCED' || status === 'NOT_SET_UP') return 'bg-red-100 text-red-700';
  if (status === 'NO_ADDRESS') return 'bg-amber-100 text-amber-800';
  return 'bg-slate-100 text-slate-600';
}
