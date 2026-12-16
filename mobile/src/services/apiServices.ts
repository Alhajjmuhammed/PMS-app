import api from './api';

const pdf = (params: object) => ({ params, responseType: 'arraybuffer' as const });

// Properties API
export const propertiesApi = {
  list: () => api.get('/properties/'),
  get: (id: number) => api.get(`/properties/${id}/`),
  create: (data: any) => api.post('/properties/', data),
  update: (id: number, data: any) => api.patch(`/properties/${id}/`, data),
  delete: (id: number) => api.delete(`/properties/${id}/`),
  
  // Companies
  companies: {
    list: () => api.get('/guests/companies/'),
    get: (id: number) => api.get(`/guests/companies/${id}/`),
    create: (data: any) => api.post('/guests/companies/', data),
    update: (id: number, data: any) => api.patch(`/guests/companies/${id}/`, data),
    delete: (id: number) => api.delete(`/guests/companies/${id}/`),
  },
  
  // Buildings
  buildings: {
    list: (params?: any) => api.get('/properties/buildings/', { params }),
    get: (id: number) => api.get(`/properties/buildings/${id}/`),
    create: (data: any) => api.post('/properties/buildings/', data),
    update: (id: number, data: any) => api.patch(`/properties/buildings/${id}/`, data),
    delete: (id: number) => api.delete(`/properties/buildings/${id}/`),
  },
  
  // Floors
  floors: {
    list: (params?: any) => api.get('/properties/floors/', { params }),
    get: (id: number) => api.get(`/properties/floors/${id}/`),
    create: (data: any) => api.post('/properties/floors/', data),
    update: (id: number, data: any) => api.patch(`/properties/floors/${id}/`, data),
    delete: (id: number) => api.delete(`/properties/floors/${id}/`),
  },
};

// Rooms API
export const roomsApi = {
  list: (params?: any) => api.get('/rooms/', { params }),
  get: (id: number) => api.get(`/rooms/${id}/`),
  create: (data: any) => api.post('/rooms/create/', data),
  update: (id: number, data: any) => api.patch(`/rooms/${id}/`, data),
  delete: (id: number) => api.delete(`/rooms/${id}/`),
  getAvailable: (params: any) => api.get('/rooms/available/', { params }),
  updateStatus: (id: number, status: string) => api.post(`/rooms/${id}/status/`, { status }),
  
  // Room Types
  types: {
    list: () => api.get('/rooms/types/'),
    get: (id: number) => api.get(`/rooms/types/${id}/`),
    create: (data: any) => api.post('/rooms/types/', data),
    update: (id: number, data: any) => api.patch(`/rooms/types/${id}/`, data),
    delete: (id: number) => api.delete(`/rooms/types/${id}/`),
  },
  
  // Room Amenities
  amenities: {
    list: () => api.get('/rooms/amenities/'),
    get: (id: number) => api.get(`/rooms/amenities/${id}/`),
    create: (data: any) => api.post('/rooms/amenities/', data),
    update: (id: number, data: any) => api.patch(`/rooms/amenities/${id}/`, data),
    delete: (id: number) => api.delete(`/rooms/amenities/${id}/`),
  },
};

// Reservations API
export const reservationsApi = {
  list: (params?: any) => api.get('/reservations/', { params }),
  get: (id: number) => api.get(`/reservations/${id}/`),
  // All rooms of a booking
  booking: (id: number) => api.get(`/reservations/bookings/${id}/`),
  create: (data: any) => api.post('/reservations/', data),
  update: (id: number, data: any) => api.patch(`/reservations/${id}/`, data),
  cancel: (id: number, reason: string) => api.post(`/reservations/${id}/cancel/`, { reason }),
  confirm: (id: number) => api.post(`/reservations/${id}/confirm/`),
  
  checkAvailability: (data: any) => api.post('/reservations/check-availability/', data),
  calculatePrice: (data: any) => api.post('/reservations/calculate-price/', data),
  // What the guest owes if he leaves now (changes nothing)
  checkOutBill: (id: number) => api.get(`/reservations/${id}/checkout/`),
  // Puts the nights that are not charged yet on the folio, so that it can be paid (no check-out)
  prepareCheckOut: (id: number) => api.post(`/reservations/${id}/checkout/`, { prepare: true }),
};

// Guests API
export const guestsApi = {
  list: (params?: any) => api.get('/guests/', { params }),
  get: (id: number) => api.get(`/guests/${id}/`),
  create: (data: any) => api.post('/guests/', data),
  update: (id: number, data: any) => api.patch(`/guests/${id}/`, data),
  delete: (id: number) => api.delete(`/guests/${id}/`),
  search: (query: string) => api.get('/guests/', { params: { search: query } }),
};

// Account API
export const accountApi = {
  changePassword: (data: { old_password: string; new_password: string; confirm_password: string }) =>
    api.post('/auth/change-password/', data),
  /** Language of the app, kept on the account: 'en' / 'sw'. */
  setLanguage: (language: string) => api.patch('/auth/me/', { language }),
};

// Front Desk API
export const frontdeskApi = {
  dashboard: () => api.get('/frontdesk/dashboard/'),
  
  checkIn: (data: any) => api.post('/frontdesk/check-in/', data),
  checkOut: (data: any) => api.post('/frontdesk/check-out/', data),
  // Check-in / check-out by reservation ID (same rules as above)
  checkInReservation: (reservationId: number, data: { room_id: number; key_cards_issued?: number }) =>
    api.post(`/frontdesk/check-in/${reservationId}/`, data),
  // 409 UNPAID_BALANCE / OPEN_ORDERS while money is open, unless someone who may allows it;
  // 409 RESTAURANT_OPEN while a connected restaurant has something open, until restaurant_checked
  checkOutReservation: (
    reservationId: number,
    data?: { key_cards_returned?: number; allow_unpaid?: boolean; reason?: string; restaurant_checked?: boolean },
  ) =>
    api.post(`/frontdesk/check-out/${reservationId}/`, data || {}),
  
  arrivals: (date?: string) => 
    api.get('/frontdesk/arrivals/', { params: { date } }),
  departures: (date?: string) => 
    api.get('/frontdesk/departures/', { params: { date } }),
  inHouse: () => api.get('/frontdesk/in-house/'),
};

// Housekeeping API
export const housekeepingApi = {
  tasks: {
    list: (params?: any) => api.get('/housekeeping/tasks/', { params }),
    get: (id: number) => api.get(`/housekeeping/tasks/${id}/`),
    create: (data: any) => api.post('/housekeeping/tasks/', data),
    update: (id: number, data: any) => api.patch(`/housekeeping/tasks/${id}/`, data),
    complete: (id: number) => api.post(`/housekeeping/tasks/${id}/complete/`),
  },
  
  rooms: {
    list: (status?: string) =>
      api.get('/housekeeping/room-status/', { params: { status } }),
    updateStatus: (roomId: number, status: string) =>
      api.post(`/housekeeping/room-status/${roomId}/update/`, { status }),
  },
};

// Maintenance API
export const maintenanceApi = {
  list: (params?: any) => api.get('/maintenance/', { params }),
  get: (id: number) => api.get(`/maintenance/${id}/`),
  // /maintenance/ and /maintenance/<id>/ are read-only legacy routes;
  // create / edit go through /maintenance/requests/
  create: (data: any) => api.post('/maintenance/requests/', data),
  update: (id: number, data: any) => api.patch(`/maintenance/requests/${id}/`, data),
  resolve: (id: number, notes: string) => 
    api.post(`/maintenance/${id}/resolve/`, { notes }),
};

// Billing API
export const billingApi = {
  // The server's PDFs, for printing and sharing: the same documents as on the web
  invoicePdf: (id: number, lang: string) => api.get(`/billing/invoices/${id}/export/`, pdf({ lang })),
  folioPdf: (id: number, lang: string) => api.get(`/billing/folios/${id}/export/`, pdf({ lang })),
  /** Every call is written to the audit log as a printed copy. */
  orderPdf: (chargeId: number, lang: string, paper: string) =>
    api.get(`/restaurant-link/charges/${chargeId}/order/pdf/`, pdf({ lang, paper })),
  /** The restaurant order behind a line on a bill, by the line's charge. */
  restaurantOrder: (chargeId: number) => api.get(`/restaurant-link/charges/${chargeId}/order/`),
  invoices: {
    list: (params?: any) => api.get('/billing/invoices/', { params }),
    get: (id: number) => api.get(`/billing/invoices/${id}/`),
    document: (id: number) => api.get(`/billing/invoices/${id}/document/`),
    create: (data: any) => api.post('/billing/invoices/', data),
    pay: (id: number, data: any) => api.post(`/billing/invoices/${id}/pay/`, data),
  },
  
  payments: {
    list: (params?: any) => api.get('/billing/payments/', { params }),
    get: (id: number) => api.get(`/billing/payments/${id}/`),
    // /billing/payments/ is list-only; payments are posted to a folio
    create: (folioId: number, data: any) => api.post(`/billing/folios/${folioId}/payments/`, data),
  },
  
  folios: {
    list: (params?: any) => api.get('/billing/folios/', { params }),
    get: (id: number) => api.get(`/billing/folios/${id}/`),
    /** The guest's bill as on the web page and the PDF. */
    document: (id: number) => api.get(`/billing/folios/${id}/document/`),
    create: (data: any) => api.post('/billing/folios/', data),
    close: (id: number) => api.post(`/billing/folios/${id}/close/`),
    addCharge: (folioId: number, data: any) => 
      api.post(`/billing/folios/${folioId}/add-charge/`, data),
  },
  
  chargeCodes: {
    list: (params?: any) => api.get('/billing/charge-codes/', { params }),
    get: (id: number) => api.get(`/billing/charge-codes/${id}/`),
    create: (data: any) => api.post('/billing/charge-codes/', data),
    update: (id: number, data: any) => api.patch(`/billing/charge-codes/${id}/`, data),
    delete: (id: number) => api.delete(`/billing/charge-codes/${id}/`),
  },
  
  // How a folio can be paid: methods, companies that may owe, loyalty points
  paymentOptions: (folioId: number) => api.get(`/billing/folios/${folioId}/payment-options/`),

  // Additional methods for new screens
  getInvoiceDetail: (id: number) => api.get(`/billing/invoices/${id}/`),
  recordPayment: (invoiceId: number, data: any) => api.post(`/billing/invoices/${invoiceId}/pay/`, data),
};

// POS API
export const posApi = {
  outlets: {
    list: () => api.get('/pos/outlets/'),
    get: (id: number) => api.get(`/pos/outlets/${id}/`),
  },
  
  menu: {
    get: (outletId: number) => api.get(`/pos/outlets/${outletId}/menu/`),
  },
  
  orders: {
    list: (params?: any) => api.get('/pos/orders/', { params }),
    get: (id: number) => api.get(`/pos/orders/${id}/`),
    create: (data: any) => api.post('/pos/orders/create/', data),
    // Single atomic call: {outlet, items: [{menu_item, quantity}], ...} -> full order
    createWithItems: (data: { outlet: number; items: { menu_item: number; quantity: number }[]; [key: string]: any }) =>
      api.post('/pos/orders/', data),
    addItem: (id: number, data: any) => api.post(`/pos/orders/${id}/add-item/`, data),
    postToRoom: (id: number, data: any) => api.post(`/pos/orders/${id}/post-to-room/`, data),
    close: (id: number) => api.post(`/pos/orders/${id}/close/`),
  },
  
  // Additional methods for new screens
  listOrders: (params?: any) => api.get('/pos/orders/', { params }),
  getOrderDetail: (id: number) => api.get(`/pos/orders/${id}/`),
};

// Rates API
export const ratesApi = {
  plans: {
    list: () => api.get('/rates/plans/'),
    get: (id: number) => api.get(`/rates/plans/${id}/`),
    create: (data: any) => api.post('/rates/plans/', data),
    update: (id: number, data: any) => api.patch(`/rates/plans/${id}/`, data),
    delete: (id: number) => api.delete(`/rates/plans/${id}/`),
  },
  
  seasons: {
    list: () => api.get('/rates/seasons/'),
    get: (id: number) => api.get(`/rates/seasons/${id}/`),
    create: (data: any) => api.post('/rates/seasons/', data),
    update: (id: number, data: any) => api.patch(`/rates/seasons/${id}/`, data),
    delete: (id: number) => api.delete(`/rates/seasons/${id}/`),
  },
  
  roomRates: {
    list: (params?: any) => api.get('/rates/room-rates/', { params }),
    get: (id: number) => api.get(`/rates/room-rates/${id}/`),
    create: (data: any) => api.post('/rates/room-rates/', data),
    update: (id: number, data: any) => api.patch(`/rates/room-rates/${id}/`, data),
    delete: (id: number) => api.delete(`/rates/room-rates/${id}/`),
  },
  
  dateRates: {
    list: (params?: any) => api.get('/rates/date-rates/', { params }),
    get: (id: number) => api.get(`/rates/date-rates/${id}/`),
    create: (data: any) => api.post('/rates/date-rates/', data),
    update: (id: number, data: any) => api.patch(`/rates/date-rates/${id}/`, data),
    delete: (id: number) => api.delete(`/rates/date-rates/${id}/`),
  },
};

// Channels API
export const channelsApi = {
  list: () => api.get('/channels/'),
  get: (id: number) => api.get(`/channels/${id}/`),
  
  propertyChannels: {
    list: () => api.get('/channels/property-channels/'),
  },
  
  roomMappings: {
    list: () => api.get('/channels/room-mappings/'),
  },
};

// Notifications API
export const notificationsApi = {
  /** The latest ones only (the list is read again every minute). */
  list: () => api.get('/notifications/', { params: { page: 1, page_size: 50 } }),
  unread: () => api.get('/notifications/unread/', { params: { page: 1, page_size: 50 } }),
  get: (id: number) => api.get(`/notifications/${id}/`),
  markRead: (id: number) => api.post(`/notifications/${id}/read/`),
  preferences: () => api.get('/notifications/preferences/'),
  savePreferences: (kinds: Record<string, boolean>) => api.patch('/notifications/preferences/', { kinds }),
};

// Reports API
export const reportsApi = {
  dashboard: () => api.get('/reports/dashboard/'),
  occupancy: (params: any) => api.get('/reports/occupancy/', { params }),
  revenue: (params: any) => api.get('/reports/revenue/', { params }),
  dailyStats: (date: string) => api.get('/reports/daily/', { params: { date } }),
};

// Payroll: only the person's own, paid payslips
export const payrollApi = {
  mySlips: () => api.get('/payroll/my-payslips/'),
  mySlip: (id: number) => api.get(`/payroll/my-payslips/${id}/`),
  mySlipPdf: (id: number, lang: string) => api.get(`/payroll/my-payslips/${id}/pdf/`, pdf({ lang })),
};

// Export all
export default {
  properties: propertiesApi,
  rooms: roomsApi,
  reservations: reservationsApi,
  guests: guestsApi,
  frontdesk: frontdeskApi,
  housekeeping: housekeepingApi,
  maintenance: maintenanceApi,
  billing: billingApi,
  pos: posApi,
  rates: ratesApi,
  channels: channelsApi,
  notifications: notificationsApi,
  reports: reportsApi,
  payroll: payrollApi,
};
