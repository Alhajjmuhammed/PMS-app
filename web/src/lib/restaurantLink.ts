/**
 * The connection with a separate restaurant POS ("charge to room"). Only hotels whose
 * server says `restaurant_link` in /auth/me have it; the screens show nothing otherwise.
 */
import api from './api';
import { getLanguage } from './i18n';

const BASE = '/api/v1/restaurant-link/';

export interface OpenOrder { id: number; order_number: string; total: string; room: string }
export interface PlanInfo {
  property: { id: number; name: string };
  plan: string;
  plans: { value: string; label: string }[];
  small_pos: { on: boolean; orders: number; open_orders: OpenOrder[]; open_count: number };
  connected: number;
}
export interface Link {
  id: number; name: string; state: 'waiting' | 'connected' | 'disconnected'; address: string; currency: string;
  connected_at: string | null; disconnected_at: string | null; last_call_at: string | null; code_until: string | null;
}
export interface LinkSettings { enabled: boolean; stay_limit: string | null; receipt_by: 'restaurant' | 'hotel' }
export interface Overview {
  settings: LinkSettings; currency: string; second_currency: string | null; links: Link[];
  can_connect: boolean; can_see_statement: boolean;
  /** The hotel itself takes no charges, whatever its switch says. */
  off_because?: '' | 'inactive' | 'billing';
}
export interface WaitingCharge { key: string; order_number: string; amount: string; currency: string }
export interface StayCharges {
  enabled: boolean; no_charges: boolean; limit: string | null; hotel_limit: string | null;
  charged: string; limit_left: string | null; currency: string; can_change: boolean;
}
export interface StatementRow {
  id: number; at: string; restaurant: string; outlet: string; cashier: string; order_number: string; room: string;
  guest: string; folio_id: number | null; folio_number: string; amount: string; currency: string;
  amount_posted: string; currency_posted: string; reversed: boolean; reversed_by: string; reverse_reason: string;
  rate_text?: string;
}
export interface Statement {
  from: string; to: string; charges: StatementRow[]; currency: string; total: string; taken_back: string;
  net_total: string;
  /** Charges of a time when the hotel had another currency. */
  other_totals?: { currency: string; total: string; taken_back: string; net_total: string }[];
  links: { id: number; name: string; connected: boolean }[];
}
export interface Difference {
  kind: string; text: string; key: string; order_number: string; room: string; guest: string; at: string;
  hotel_amount: string | null; restaurant_amount: string | null; currency: string;
}
/** What a restaurant still has open for a guest who wants to leave (part of the check-out bill). */
export interface OpenAtRestaurant {
  restaurant: string; asked: boolean; currency: string;
  orders: { number: string; total: string; status: string }[]; pending: { amount: string; currency?: string }[];
}

export const restaurantLink = {
  plan: () => api.get<PlanInfo>(`${BASE}plan/`).then((r) => r.data),
  savePlan: (plan: string, confirm: boolean) => api.put<PlanInfo>(`${BASE}plan/`, { plan, confirm }).then((r) => r.data),
  overview: () => api.get<Overview>(BASE).then((r) => r.data),
  save: (data: Partial<LinkSettings>) => api.patch<Overview>(BASE, data).then((r) => r.data),
  /** The code is in this one answer only. */
  newCode: (linkId?: number) => api.post<{ code: string; valid_until: string }>(
    linkId ? `${BASE}links/${linkId}/code/` : `${BASE}links/`, {}).then((r) => r.data),
  test: (linkId: number) => api.post<{ ok: boolean; enabled: boolean; message: string }>(
    `${BASE}links/${linkId}/test/`, {}).then((r) => r.data),
  disconnect: (linkId: number, confirm: boolean) => api.post(`${BASE}links/${linkId}/disconnect/`, { confirm }),
  stay: (reservationId: number) => api.get<StayCharges>(`${BASE}stays/${reservationId}/`).then((r) => r.data),
  saveStay: (reservationId: number, data: { no_charges: boolean; limit: string | null }) =>
    api.patch<StayCharges>(`${BASE}stays/${reservationId}/`, data).then((r) => r.data),
  statement: (params: { from: string; to: string; link?: string }) =>
    api.get<Statement>(`${BASE}statement/`, { params }).then((r) => r.data),
  statementFile: (params: { from: string; to: string; link?: string }) =>
    api.get(`${BASE}statement/`, { params: { ...params, export: 'csv', lang: getLanguage() }, responseType: 'blob' }).then((r) => r.data as Blob),
  differences: (linkId: number, from: string, to: string) => api.get<{ differences: Difference[]; matched: number }>(
    `${BASE}links/${linkId}/differences/`, { params: { from, to } }).then((r) => r.data),
};
