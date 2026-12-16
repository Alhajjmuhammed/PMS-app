import type { OpenAtRestaurant } from './restaurantLink';
import api from './api';
import type { SecondCurrency } from './secondCurrency';

export interface Reservation {
  id: number;
  guest: {
    id: number;
    first_name: string;
    last_name: string;
    email: string;
  };
  room: {
    id: number;
    number: string;
    type: {
      name: string;
    };
  };
  check_in: string;
  check_out: string;
  status: string;
  total_amount: number;
  adults: number;
  children: number;
  special_requests?: string;
}

export interface Room {
  id: number;
  room_number: string;
  status: string;
  room_type?: number;
  room_type_name?: string;
  room_type_detail?: {
    id: number;
    name: string;
    base_rate: number;
    max_occupancy?: number;
    bed_type?: string;
  };
  floor_name?: string;
}

export interface Guest {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  id_type?: string;
  id_number?: string;
  nationality?: string;
  total_reservations?: number;
}

export interface CheckOutBill {
  billing: boolean;
  amount: string;
  second_currency?: SecondCurrency | null;
  credit: string;
  folio_id: number | null;
  folio_number: string | null;
  folios: { id: number; folio_number: string; balance: string }[];
  unposted_nights: { date: string; room: string; amount: string }[];
  open_orders: { id: number; order_number: string; outlet: string; total: string }[];
  open_orders_total: string;
  can_allow_unpaid: boolean;
  /** Connected restaurants that still have something open or could not be asked. */
  restaurants?: OpenAtRestaurant[];
}

export interface Quote {
  nights: number;
  rate_plan_name: string | null;
  daily_rates: { date: string; rate: number; season: string }[];
  subtotal: number;
  tax_amount: number;
  total_amount: number;
}

export const reservationService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/reservations/', { params });
    return response.data;
  },

  async getById(id: number) {
    const response = await api.get(`/api/v1/reservations/${id}/`);
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/reservations/create/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/reservations/${id}/`, data);
    return response.data;
  },

  async cancel(id: number, reason?: string) {
    const response = await api.post(`/api/v1/reservations/${id}/cancel/`, { reason: reason ?? '' });
    return response.data;
  },

  async checkIn(reservationId: number, roomId: number) {
    const response = await api.post('/api/v1/frontdesk/check-in/', {
      reservation_id: reservationId,
      room_id: roomId,
    });
    return response.data;
  },

  /** What the guest owes if he leaves now (changes nothing). */
  async checkOutBill(id: number): Promise<CheckOutBill> {
    const response = await api.get(`/api/v1/reservations/${id}/checkout/`);
    return response.data;
  },

  /** Put the nights that are not charged yet on the folio, so that it can be paid. */
  async prepareCheckOut(id: number): Promise<CheckOutBill> {
    const response = await api.post(`/api/v1/reservations/${id}/checkout/`, { prepare: true });
    return response.data;
  },

  /** 409 UNPAID_BALANCE / OPEN_ORDERS while money is open, unless someone who may allows it. */
  async checkOut(id: number, data: { allow_unpaid?: boolean; reason?: string; restaurant_checked?: boolean } = {}) {
    const response = await api.post(`/api/v1/reservations/${id}/checkout/`, data);
    return response.data;
  },

  /** Price of a stay: the same that the booking will get. */
  async quote(data: {
    room_type_id: number; check_in_date: string; check_out_date: string; adults: number; children: number;
  }): Promise<Quote> {
    const response = await api.post('/api/v1/reservations/calculate-price/', data);
    return response.data;
  },

  async confirm(id: number) {
    const response = await api.post(`/api/v1/reservations/${id}/confirm/`);
    return response.data;
  },

  async reinstate(id: number) {
    const response = await api.post(`/api/v1/reservations/${id}/reinstate/`);
    return response.data;
  },

  async noShow(id: number) {
    const response = await api.post(`/api/v1/reservations/${id}/no-show/`);
    return response.data;
  },
};

export const roomService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/rooms/', { params });
    return response.data;
  },

  async getAvailability(check_in: string, check_out: string) {
    const response = await api.get('/api/v1/rooms/availability/', {
      params: { check_in, check_out },
    });
    return response.data;
  },

  async getById(id: number) {
    const response = await api.get(`/api/v1/rooms/${id}/`);
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/rooms/create/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/rooms/${id}/`, data);
    return response.data;
  },

  async delete(id: number) {
    await api.delete(`/api/v1/rooms/${id}/`);
  },

  async updateStatus(id: number, status: string) {
    const response = await api.post(`/api/v1/rooms/${id}/status/`, { status });
    return response.data;
  },
};

export interface Building {
  id: number;
  property: number;
  property_name?: string;
  name: string;
  code: string;
  floors: number;
  description?: string;
  is_active: boolean;
  floor_count?: number;
  building_floors?: Floor[];
}

export interface Floor {
  id: number;
  building: number;
  building_name?: string;
  number: number;
  name: string;
  description: string;
}

export const buildingService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/properties/buildings/', { params });
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/properties/buildings/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/properties/buildings/${id}/`, data);
    return response.data;
  },

  async delete(id: number) {
    await api.delete(`/api/v1/properties/buildings/${id}/`);
  },
};

export const floorService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/properties/floors/', { params });
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/properties/floors/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/properties/floors/${id}/`, data);
    return response.data;
  },

  async delete(id: number) {
    await api.delete(`/api/v1/properties/floors/${id}/`);
  },
};

export const roomTypeService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/rooms/types/', { params });
    return response.data;
  },

  async getActive() {
    const response = await api.get('/api/v1/rooms/types/active/');
    return response.data;
  },

  async getById(id: number) {
    const response = await api.get(`/api/v1/rooms/types/${id}/`);
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/rooms/types/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/rooms/types/${id}/`, data);
    return response.data;
  },

  async delete(id: number) {
    await api.delete(`/api/v1/rooms/types/${id}/`);
  },
};

export const guestService = {
  async getAll(params?: any) {
    const response = await api.get('/api/v1/guests/', { params });
    return response.data;
  },

  async getById(id: number) {
    const response = await api.get(`/api/v1/guests/${id}/`);
    return response.data;
  },

  async create(data: any) {
    const response = await api.post('/api/v1/guests/', data);
    return response.data;
  },

  async update(id: number, data: any) {
    const response = await api.patch(`/api/v1/guests/${id}/`, data);
    return response.data;
  },

  async delete(id: number) {
    await api.delete(`/api/v1/guests/${id}/`);
  },
};
