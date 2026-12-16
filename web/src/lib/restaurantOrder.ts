/** The restaurant order behind a line on a guest's bill (backend apps/poslink/order_copy.py). */
import api from './api';

export interface OrderItem { name: string; qty: number; price: string; amount: string }
/** What the restaurant sent. Information only: what is on the bill is in RestaurantOrder itself. */
export interface OrderCopy {
  /** The restaurant's, the same as RestaurantOrder.currency; all amounts in here are in it. */
  currency: string;
  taken_at: string | null; placed_at: string | null;
  /** Asked for after the charge: the order as it was then, and whether it had changed. */
  later: boolean; changed: boolean;
  type: string; table: string; items: OrderItem[]; more: number;
  part: { kind: 'whole' | 'items' | 'equal' | 'equal_rest' | 'amount'; person?: number; people?: number };
  /** A split by items: the part of the amount that is not the price of the items. */
  rest: string | null;
  subtotal: string; discount: string; service_charge: string; delivery_fee: string; tax: string; total: string;
}
export interface RestaurantOrder {
  id: number; hotel: string; restaurant: string; order_number: string; room: string; guest: string; cashier: string;
  folio_id: number | null; folio_number: string; charged_at: string;
  /** In the restaurant's currency. */
  amount: string; currency: string; tax: string;
  /** On the bill, in the hotel's currency, at the rate stored with the charge. */
  amount_posted: string; currency_posted: string; rate_text: string;
  taken_back: { at: string | null; by: string; reason: string } | null;
  /** "This is not a fiscal receipt." in the words of the hotel's place; missing on old servers. */
  not_fiscal?: string;
  copy: OrderCopy | null;
  /** Why there is no copy, and whether asking again may help; then only `lines` are known. */
  missing: string; again: boolean; lines: { name: string; qty: string; amount: string | null }[];
}

const address = (id: number | string) => `/api/v1/restaurant-link/charges/${id}/order/`;

export const restaurantOrder = {
  get: (id: number | string) => api.get<RestaurantOrder>(address(id)).then((r) => r.data),
  /** Written to the audit log before it is printed. */
  printed: (id: number | string) => api.post(`${address(id)}printed/`, {}),
};
