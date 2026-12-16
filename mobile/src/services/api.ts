import { tServer } from '../i18n';
import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import * as SecureStore from 'expo-secure-store';
import { API_URL, TOKEN_KEY, REFRESH_TOKEN_KEY, REQUEST_TIMEOUT } from '../config/env';
import { authEvents } from '../utils/authEvents';
import { isUnreachable, setReachable } from '../utils/reachable';
import { shouldHandleUnauthorized } from '../utils/authEndpoints';
import { actingPropertyHeaders, getActingPropertyId, setActingPropertyId } from '../utils/actingProperty';

const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: REQUEST_TIMEOUT,
});

const MAX_PAGES = 20;

/**
 * The backend paginates list endpoints as {count, next, previous, results}.
 * Screens expect plain arrays, so list responses are unwrapped here into an
 * array that also keeps `results` and `count` for screens that read those.
 */
const isPaginated = (data: any): boolean =>
  !!data && typeof data === 'object' && !Array.isArray(data) &&
  Array.isArray(data.results) && 'count' in data;

const toList = (items: any[], count: number) =>
  Object.assign(items, { results: items, count });

// Request interceptor to add auth token and ask for large pages
api.interceptors.request.use(
  async (config) => {
    const token = await SecureStore.getItemAsync(TOKEN_KEY);
    if (token) {
      config.headers.Authorization = `Token ${token}`;
    }
    // System admin working on a chosen property
    for (const [name, value] of Object.entries(actingPropertyHeaders())) {
      config.headers[name] = value;
    }
    if ((config.method || 'get').toLowerCase() === 'get') {
      const params = config.params || {};
      if (params.page === undefined && params.page_size === undefined) {
        config.params = { ...params, page_size: 1000 };
      }
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

// Response interceptor: unwrap pagination, end the session on 401, format errors
api.interceptors.response.use(
  async (response) => {
    setReachable(true);
    const data = response.data;
    if (!isPaginated(data)) return response;
    const items = [...data.results];
    // Follow further pages unless the caller asked for a specific page
    let next: string | null = response.config.params?.page !== undefined ? null : data.next;
    let pages = 1;
    while (next && pages < MAX_PAGES) {
      const page = await axios.get(next, {
        headers: { Authorization: response.config.headers?.Authorization, ...actingPropertyHeaders() },
        timeout: REQUEST_TIMEOUT,
      });
      items.push(...(page.data?.results || []));
      next = page.data?.next || null;
      pages += 1;
    }
    response.data = toList(items, data.count);
    return response;
  },
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig | undefined;
    if (error.response) error.response.data = readable(error.response.data);
    if (!axios.isCancel(error)) setReachable(!isUnreachable(error.response?.status));

    // The backend uses DRF Token auth (no refresh endpoint): a 401 on an
    // authenticated request means the token is gone/expired -> log out.
    // Every request is rejected straight away (no queue), so parallel 401s
    // can never leave a caller waiting forever. Auth endpoints (login, MFA
    // verify) are skipped so their errors reach the screen.
    const hadToken = !!originalRequest?.headers?.Authorization;
    if (shouldHandleUnauthorized(error.response?.status, originalRequest?.url, hadToken)) {
      await SecureStore.deleteItemAsync(TOKEN_KEY).catch(() => null);
      await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY).catch(() => null);
      authEvents.emitUnauthorized();
    }

    // A 403 is "you may not do this": never a reason to log out; the
    // server's detail ("You do not have permission to ...") is shown as is.
    // What the user may do may have changed: AuthContext re-reads /auth/me
    // (throttled; not for /auth/me itself).
    const errorMessage = formatErrorMessage(error);
    const respData: any = error.response?.data;
    if (error.response?.status === 403 && !isProfileUrl(originalRequest?.url)) {
      authEvents.emitForbidden();
    }
    // The chosen property no longer exists (any request): forget it and tell the user.
    if (isBadProperty(error.response?.status, respData) && getActingPropertyId()) {
      await setActingPropertyId(null);
      authEvents.emitPropertyGone();
    }

    return Promise.reject({
      ...error,
      message: errorMessage,
      statusCode: error.response?.status,
      code: (respData && typeof respData === 'object' && respData.code) || error.code,
      permission: respData && typeof respData === 'object' ? respData.permission : undefined,
    });
  }
);

export default api;

/** The answer to a refused PDF comes as bytes: the JSON in it, so that its message is shown. */
export function readable(data: any): any {
  if (!(data instanceof ArrayBuffer) && Object.prototype.toString.call(data) !== '[object ArrayBuffer]') return data;
  const bytes = Array.from(new Uint8Array(data).slice(0, 20000), (b) => `%${b.toString(16).padStart(2, '0')}`);
  try {
    return JSON.parse(decodeURIComponent(bytes.join('')));
  } catch {
    return undefined;
  }
}

/** A server text in the user's language when sw.json knows it, else as sent. */
const known = (text: any) => (typeof text === 'string' ? tServer(text) : text);

/** The message to show for a failed request (403: the server's detail first). */
export function formatErrorMessage(error: AxiosError | any): string {
  const status = error?.response?.status;
  const respData: any = error?.response?.data;
  if (status === 403) {
    return known((typeof respData?.detail === 'string' && respData.detail)
      || respData?.error
      || respData?.message
      || 'You do not have permission to do this.');
  }
  const firstFieldError = respData && typeof respData === 'object'
    ? Object.values(respData).flat().find((v) => typeof v === 'string')
    : undefined;
  return known(respData?.message
    || respData?.error
    || respData?.detail
    || firstFieldError
    || (isUnreachable(status) ? 'Cannot reach the server. Check your connection and try again.' : 'An unexpected error occurred'));
}

/** 400 {code: "bad_property"}: the X-Property-Id sent is unknown to the server. */
export function isBadProperty(status: number | undefined, data: any): boolean {
  return status === 400 && !!data && typeof data === 'object' && data.code === 'bad_property';
}

/** GET /auth/me/ (its 403s must not trigger another /auth/me). */
export function isProfileUrl(url?: string): boolean {
  return !!url && url.split('?')[0].replace(/^.*\/api\/v1/, '').startsWith('/auth/me');
}

/** Whether a rejected request was refused for lack of permission. */
export function isForbidden(error: any): boolean {
  return (error?.statusCode ?? error?.response?.status) === 403;
}

/** A row of the "assign to" pickers (GET .../assignable-staff/). */
export interface AssignableStaff {
  id: number;
  name: string;
  email: string;
  role: string;
}

// Auth API
export const authApi = {
  login: (email: string, password: string) =>
    api.post('/auth/login/', { email, password }),
  // No logout call: the server keeps ONE token per account and /auth/logout/
  // deletes it, which would sign the user out on every other device (and the
  // web app) too. Logging out is local only (AuthContext.logout), like on web.
  getProfile: () => api.get('/auth/me/'),
  verifyMFA: (mfa_token: string, mfa_code: string) =>
    api.post('/auth/mfa/verify/', { mfa_token, mfa_code }),
};

// Housekeeping API
export const housekeepingApi = {
  getTasks: (params?: { status?: string; date?: string }) =>
    api.get('/housekeeping/tasks/', { params }),
  getMyTasks: () => api.get('/housekeeping/tasks/my-tasks/'),
  getTaskDetail: (id: number) => api.get(`/housekeeping/tasks/${id}/`),
  startTask: (id: number) => api.post(`/housekeeping/tasks/${id}/start/`),
  // The server reads no body here; notes are saved on the task (PATCH notes)
  completeTask: (id: number) => api.post(`/housekeeping/tasks/${id}/complete/`),
  // PATCH needs housekeeping.tasks (and supervise for other people's tasks)
  updateTask: (id: number, data: { notes?: string }) => api.patch(`/housekeeping/tasks/${id}/`, data),
  // "Assign to" picker: staff who can do housekeeping work (needs housekeeping.tasks)
  getAssignableStaff: () => api.get<AssignableStaff[]>('/housekeeping/assignable-staff/'),
  getRoomStatus: (floor?: number) =>
    api.get('/housekeeping/room-status/', { params: { floor } }),
};

// Maintenance API
export const maintenanceApi = {
  getRequests: (params?: { status?: string; priority?: string }) =>
    api.get('/maintenance/requests/', { params }),
  getMyRequests: () => api.get('/maintenance/my-requests/'),
  getRequestDetail: (id: number) => api.get(`/maintenance/requests/${id}/`),
  createRequest: (data: any) => api.post('/maintenance/requests/create/', data),
  startRequest: (id: number) => api.post(`/maintenance/requests/${id}/start/`),
  claimRequest: (id: number) => api.post(`/maintenance/requests/${id}/claim/`),
  assignRequest: (id: number, assignedTo: number) =>
    api.post(`/maintenance/requests/${id}/assign/`, { assigned_to: assignedTo }),
  // Server fields: resolution_notes (required), parts_cost and labor_hours (numbers >= 0)
  completeRequest: (
    id: number,
    data: { resolution_notes: string; parts_cost?: string; labor_hours?: string },
  ) => api.post(`/maintenance/requests/${id}/complete/`, data),
  // "Assign to" picker: staff who can do maintenance work (needs maintenance.assign)
  getAssignableStaff: () => api.get<AssignableStaff[]>('/maintenance/assignable-staff/'),
};

// Front Desk API
export const frontdeskApi = {
  getDashboard: () => api.get('/frontdesk/dashboard/'),
  checkIn: (data: any) => api.post('/frontdesk/check-in/', data),
  checkOut: (data: any) => api.post('/frontdesk/check-out/', data),
};

// Rooms API
export const roomsApi = {
  getRooms: (params?: { status?: string; floor?: number }) =>
    api.get('/rooms/', { params }),
  getRoomDetail: (id: number) => api.get(`/rooms/${id}/`),
  updateRoomStatus: (id: number, data: any) =>
    api.post(`/rooms/${id}/status/`, data),
  getAvailability: (checkIn: string, checkOut: string) =>
    api.get('/rooms/availability/', { params: { check_in: checkIn, check_out: checkOut } }),
};

// Reports API
export const reportsApi = {
  getDashboardStats: () => api.get('/reports/dashboard/'),
};
