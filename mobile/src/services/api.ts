import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import * as SecureStore from 'expo-secure-store';
import { API_URL, TOKEN_KEY, REFRESH_TOKEN_KEY, REQUEST_TIMEOUT } from '../config/env';
import { authEvents } from '../utils/authEvents';

const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: REQUEST_TIMEOUT,
});

let isRefreshing = false;
let refreshSubscribers: Array<(token: string) => void> = [];

// Function to handle token refresh subscribers
const subscribeTokenRefresh = (cb: (token: string) => void) => {
  refreshSubscribers.push(cb);
};

const onRefreshed = (token: string) => {
  refreshSubscribers.forEach((cb) => cb(token));
  refreshSubscribers = [];
};

// Function to refresh access token
const refreshAccessToken = async (): Promise<string | null> => {
  try {
    const refreshToken = await SecureStore.getItemAsync(REFRESH_TOKEN_KEY);
    if (!refreshToken) {
      return null;
    }

    const response = await axios.post(`${API_URL}/auth/token/refresh/`, {
      refresh: refreshToken,
    });

    const { access, refresh: newRefresh } = response.data;
    
    if (access) {
      await SecureStore.setItemAsync(TOKEN_KEY, access);
      if (newRefresh) {
        await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, newRefresh);
      }
      return access;
    }
    
    return null;
  } catch (error) {
    console.error('Token refresh failed:', error);
    // Clear tokens on refresh failure
    await SecureStore.deleteItemAsync(TOKEN_KEY);
    await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY);
    authEvents.emitUnauthorized();
    return null;
  }
};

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

// Response interceptor to handle errors and token refresh
api.interceptors.response.use(
  async (response) => {
    const data = response.data;
    if (!isPaginated(data)) return response;
    const items = [...data.results];
    // Follow further pages unless the caller asked for a specific page
    let next: string | null = response.config.params?.page !== undefined ? null : data.next;
    let pages = 1;
    while (next && pages < MAX_PAGES) {
      const page = await axios.get(next, {
        headers: { Authorization: response.config.headers?.Authorization },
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
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };
    
    // Handle 401 errors with token refresh
    if (error.response?.status === 401 && !originalRequest._retry) {
      if (isRefreshing) {
        // Wait for token refresh to complete
        return new Promise((resolve) => {
          subscribeTokenRefresh(async (token: string) => {
            if (originalRequest.headers) {
              originalRequest.headers.Authorization = `Token ${token}`;
            }
            resolve(api(originalRequest));
          });
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      const newToken = await refreshAccessToken();
      
      if (newToken) {
        isRefreshing = false;
        onRefreshed(newToken);
        
        if (originalRequest.headers) {
          originalRequest.headers.Authorization = `Token ${newToken}`;
        }
        return api(originalRequest);
      } else {
        isRefreshing = false;
        await SecureStore.deleteItemAsync(TOKEN_KEY);
        await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY);
        authEvents.emitUnauthorized();
      }
    }
    
    // Format error message
    const respData: any = error.response?.data;
    const firstFieldError = respData && typeof respData === 'object'
      ? Object.values(respData).flat().find((v) => typeof v === 'string')
      : undefined;
    const errorMessage = respData?.message
      || respData?.error
      || respData?.detail
      || firstFieldError 
      || error.message 
      || 'An unexpected error occurred';
    
    return Promise.reject({
      ...error,
      message: errorMessage,
      statusCode: error.response?.status,
    });
  }
);

export default api;

// Auth API
export const authApi = {
  login: (email: string, password: string) =>
    api.post('/auth/login/', { email, password }),
  logout: () => api.post('/auth/logout/'),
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
  completeTask: (id: number, data?: { notes?: string; photos?: string[] }) =>
    api.post(`/housekeeping/tasks/${id}/complete/`, data),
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
  completeRequest: (id: number, data: any) =>
    api.post(`/maintenance/requests/${id}/complete/`, data),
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
