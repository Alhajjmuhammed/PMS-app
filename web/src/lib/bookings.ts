import api from './api';
import { msg } from './i18n';
import type { PaymentOptions } from './payments';

/** Bookings of several rooms (each room is a reservation) and groups that keep rooms. */
const BOOKINGS = '/api/v1/reservations/bookings/';
const GROUPS = '/api/v1/reservations/groups/';

export interface RoomWanted {
  room_type_id: number;
  adults: number;
  children: number;
  guest_name?: string;
  room_rate?: string;
}

export interface BookedRoom {
  id: number;
  confirmation_number: string;
  status: string;
  guest: { id: number; name: string };
  room_type: number | null;
  room_type_name: string | null;
  room_number: string | null;
  check_in_date: string;
  check_out_date: string;
  nights: number;
  adults: number;
  children: number;
  total_amount: string;
  can_confirm: boolean;
  can_cancel: boolean;
  /** null: no bill yet, or the user may not see bills. */
  bill: { id: number; folio_number: string; status: string; total: string; paid: string; balance: string } | null;
}

export interface Booking {
  id: number;
  code: string;
  created_at: string;
  created_by_name: string | null;
  guest: { id: number; first_name: string; last_name: string; email?: string; phone?: string };
  group: { id: number; code: string; name: string } | null;
  check_in_date: string | null;
  check_out_date: string | null;
  currency: string;
  rooms: BookedRoom[];
  totals: {
    rooms: number;
    statuses: Record<string, number>;
    price: string;
    /** null: the user may not see bills. */
    bills: { total: string; paid: string; balance: string } | null;
  };
}

/** Answer after rooms were booked; booking is null when it was one room. */
export interface RoomsMade {
  id: number;
  booking: Booking | null;
  reservations: { id: number; confirmation_number: string }[];
  replayed?: boolean;
}

export interface BookingPaymentOptions extends Omit<PaymentOptions, 'folio'> {
  booking: number;
  bills: { folio: number; folio_number: string; guest: string; reservation: number; amount_due: string }[];
}

export type HoldState = 'NO_ROOMS' | 'HOLDING' | 'RELEASED' | 'OVER' | 'CANCELLED';

export interface GroupRoom { room_type: number; room_type_name: string; rooms: number; picked_up: number; left: number }

export interface Group {
  id: number;
  name: string;
  code: string;
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  check_in_date: string;
  check_out_date: string;
  cutoff_date: string | null;
  nights: number;
  rooms_blocked: number;
  rooms_picked_up: number;
  status: 'TENTATIVE' | 'CONFIRMED' | 'CANCELLED';
  group_rate: string;
  deposit_required: string;
  notes: string;
  rooms: GroupRoom[];
  hold_state: HoldState;
}

export const bookingPaymentsUrl = (id: number) => `/api/v1/billing/bookings/${id}/payments/`;

export const bookingService = {
  get: async (id: number | string): Promise<Booking> => (await api.get(`${BOOKINGS}${id}/`)).data,
  create: async (data: Record<string, unknown>): Promise<RoomsMade> => (await api.post(BOOKINGS, data)).data,
  confirm: async (id: number): Promise<Booking> => (await api.post(`${BOOKINGS}${id}/confirm/`)).data,
  cancel: async (id: number, reason: string): Promise<Booking & { cancelled: number[]; kept: { id: number; status: string }[] }> =>
    (await api.post(`${BOOKINGS}${id}/cancel/`, { reason })).data,
  /** More rooms on the dates of this reservation, which may still be a booking of one room. */
  addRooms: async (reservationId: number, data: Record<string, unknown>): Promise<RoomsMade> =>
    (await api.post(`/api/v1/reservations/${reservationId}/more-rooms/`, data)).data,
  pay: async (id: number, data: Record<string, unknown>): Promise<{ payments: unknown[]; balance: string; replayed?: boolean }> =>
    (await api.post(bookingPaymentsUrl(id), data)).data,
};

export const groupService = {
  list: async (): Promise<Group[]> => {
    const { data } = await api.get(GROUPS, { params: { page_size: 500, ordering: '-check_in_date' } });
    return data.results ?? data;
  },
  get: async (id: number | string): Promise<Group> => (await api.get(`${GROUPS}${id}/`)).data,
  create: async (data: Record<string, unknown>): Promise<Group & { replayed?: boolean }> => (await api.post(GROUPS, data)).data,
  update: async (id: number, data: Record<string, unknown>): Promise<Group> => (await api.patch(`${GROUPS}${id}/`, data)).data,
  confirm: async (id: number): Promise<Group> => (await api.post(`${GROUPS}${id}/confirm/`)).data,
  cancel: async (id: number, cancelBookings: boolean): Promise<Group & { cancelled: number; kept: string[] }> =>
    (await api.post(`${GROUPS}${id}/cancel/`, { cancel_bookings: cancelBookings })).data,
  reservations: async (id: number | string): Promise<any[]> => {
    const { data } = await api.get('/api/v1/reservations/', { params: { group: id, page_size: 500 } });
    return data.results ?? data;
  },
};

/** Why a room of a booking cannot be cancelled, by its status. */
export const WHY_NOT_CANCELLED: Record<string, string> = {
  CHECKED_IN: msg('The guest is in the house: check the guest out instead.'),
  CHECKED_OUT: msg('The guest has left already.'),
  NO_SHOW: msg('Marked as no-show.'),
  CANCELLED: msg('Cancelled already.'),
};

/** What a group keeps now, in one line. */
export const HOLD_TEXT: Record<HoldState, string> = {
  NO_ROOMS: msg('Keeps no rooms yet: choose room types'),
  HOLDING: msg('Keeps rooms'),
  RELEASED: msg('The date has passed: rooms not booked are free for others'),
  OVER: msg('The dates of the group are over'),
  CANCELLED: msg('Cancelled: keeps no rooms'),
};
