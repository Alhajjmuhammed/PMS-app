import axios, { AxiosInstance, AxiosRequestConfig, AxiosResponse } from 'axios';
import { getActingProperty, setActingProperty } from './actingProperty';
import {
  API_NOTICE_EVENT, ApiNotice, PERMISSIONS_STALE_EVENT, apiErrorMessage, isBadPropertyError,
} from './apiErrors';
import { t } from './i18n';
import { loadFailed, loadWorked } from './loadFailures';
import { forgetUnsaved } from './unsaved';

/**
 * Extra request option: `quiet: true` - a 403 of this request is expected and
 * handled by the caller (e.g. an optional lookup), so no toast is shown.
 */
declare module 'axios' {
  interface AxiosRequestConfig {
    quiet?: boolean;
    /** Set by the client: the page that asked. */
    askedFrom?: string;
  }
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

// Endpoints whose 401 means "wrong credentials / code", not "session expired".
// Their errors must reach the calling page (login, MFA, password reset) instead
// of triggering the global clear-tokens-and-redirect handling.
const AUTH_ENDPOINTS = [
  '/api/v1/auth/login/',
  '/api/v1/auth/mfa/verify/',
  '/api/v1/auth/logout/',
  '/api/v1/accounts/password-reset/',
];

export function isAuthEndpoint(url?: string): boolean {
  if (!url) return false;
  const path = url.split('?')[0];
  return AUTH_ENDPOINTS.some((ep) => path.includes(ep));
}

/**
 * Whether a failed response should end the session (clear token + go to /login).
 * Only a 401 on a request that actually carried a token, and not one of the
 * auth endpoints above.
 */
export function shouldHandleUnauthorized(status: number | undefined, url: string | undefined, hadToken: boolean): boolean {
  return status === 401 && hadToken && !isAuthEndpoint(url);
}

/**
 * A 403 must never be silent: every page gets the server's message as a toast
 * (components/ApiNotices.tsx). Auth endpoints are left to their pages (login
 * shows "property inactive" itself). A 403 never ends the session.
 */
export function shouldAnnounceForbidden(status: number | undefined, url: string | undefined): boolean {
  return status === 403 && !isAuthEndpoint(url);
}

function emit(name: string, detail?: any) {
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(name, { detail }));
}

class APIClient {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: API_BASE_URL,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Request interceptor - Add auth token
    this.client.interceptors.request.use(
      (config) => {
        if (typeof window !== 'undefined') config.askedFrom = window.location.pathname;
        const token = this.getAccessToken();
        if (token) {
          config.headers.Authorization = `Token ${token}`;
          // System admin working on one property (ignored by the server for others).
          // A request may pass X-Property-Id: '' to ask without the property.
          const headers: any = config.headers;
          const explicit = typeof headers.get === 'function' ? headers.get('X-Property-Id') : headers['X-Property-Id'];
          const acting = getActingProperty();
          if (explicit === '' || explicit === null) {
            if (typeof headers.delete === 'function') headers.delete('X-Property-Id');
            else delete headers['X-Property-Id'];
          } else if (explicit === undefined && acting) {
            headers['X-Property-Id'] = String(acting.id);
          }
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    // Response interceptor - Handle token refresh
    this.client.interceptors.response.use(
      (response) => {
        // Accepted by the server: what was typed is saved. (Asking for a price or reading a notification saves nothing.)
        if ((response.config.method ?? 'get') !== 'get' && !/calculate-price|notifications/.test(response.config.url ?? '')) forgetUnsaved();
        if (response.config.method === 'get') loadWorked(response.config.url);
        return response;
      },
      async (error) => {
        const originalRequest = error.config;

        // If 401 on an authenticated request - session is gone: clear tokens and
        // redirect to login. Auth endpoints (login, MFA verify, password reset)
        // are excluded so the page can show the error.
        const hadToken = !!originalRequest?.headers?.Authorization;
        if (
          originalRequest &&
          !originalRequest._retry &&
          shouldHandleUnauthorized(error.response?.status, originalRequest.url, hadToken)
        ) {
          originalRequest._retry = true;
          this.clearTokens();
          if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
            window.location.href = '/login?ended=1';
          }
        }

        const status = error.response?.status;
        const data = error.response?.data;
        // A 4xx is an answer the page deals with; no answer or a broken server is not.
        if (originalRequest?.method === 'get' && originalRequest.responseType !== 'blob' && !axios.isCancel(error) && (status === undefined || status >= 500)) {
          loadFailed(originalRequest.url, originalRequest.askedFrom);
        }
        if (shouldAnnounceForbidden(status, originalRequest?.url)) {
          if (!originalRequest?.quiet) {
            const notice: ApiNotice = {
              message: apiErrorMessage(error, 'You do not have permission to do this.'),
              status: 403,
              permission: data?.permission ?? null,
            };
            emit(API_NOTICE_EVENT, notice);
          }
          // What the user may do might have changed: re-read /auth/me.
          emit(PERMISSIONS_STALE_EVENT);
        } else if (isBadPropertyError(error) && getActingProperty()) {
          // The chosen property no longer exists. Forget it (AuthContext retries
          // /auth/me without it instead of signing the user out).
          setActingProperty(null);
          emit(API_NOTICE_EVENT, { message: t('The chosen property does not exist any more. Choose another one.'), status: 400 });
        }

        return Promise.reject(error);
      }
    );
  }

  // Token management
  getAccessToken(): string | null {
    if (typeof window === 'undefined') return null;
    return localStorage.getItem('access_token');
  }

  getRefreshToken(): string | null {
    if (typeof window === 'undefined') return null;
    return localStorage.getItem('refresh_token');
  }

  setAccessToken(token: string): void {
    if (typeof window !== 'undefined') {
      localStorage.setItem('access_token', token);
    }
  }

  setRefreshToken(token: string): void {
    if (typeof window !== 'undefined') {
      localStorage.setItem('refresh_token', token);
    }
  }

  clearTokens(): void {
    if (typeof window !== 'undefined') {
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      localStorage.removeItem('acting_property');
      sessionStorage.removeItem('acting_property');
    }
  }

  // HTTP methods
  /**
   * GET. For paginated list endpoints ({count, next, results}) this fetches
   * every page and returns them merged as one page, so screens never silently
   * stop at the server's page size. Requests that ask for a specific `page`
   * (screens with their own pager) are passed through unchanged.
   */
  async get<T = any>(url: string, config?: AxiosRequestConfig): Promise<AxiosResponse<T>> {
    const params = { ...(config?.params || {}) };
    const explicitPage = 'page' in params || /[?&]page=/.test(url);
    if (explicitPage) {
      return this.client.get<T>(url, config);
    }
    if (!('page_size' in params) && !/[?&]page_size=/.test(url)) {
      params.page_size = 1000;
    }
    const first = await this.client.get<T>(url, { ...config, params });
    const data: any = first.data;
    if (data && Array.isArray(data.results) && data.next) {
      const results = [...data.results];
      let page = 2;
      let next = data.next;
      while (next && page <= 100) {
        const resp = await this.client.get<any>(url, { ...config, params: { ...params, page } });
        results.push(...(resp.data?.results || []));
        next = resp.data?.next;
        page += 1;
      }
      (first as any).data = { ...data, results, next: null, previous: null };
    }
    return first;
  }

  async post<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<AxiosResponse<T>> {
    return this.client.post<T>(url, data, config);
  }

  async put<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<AxiosResponse<T>> {
    return this.client.put<T>(url, data, config);
  }

  async patch<T = any>(url: string, data?: any, config?: AxiosRequestConfig): Promise<AxiosResponse<T>> {
    return this.client.patch<T>(url, data, config);
  }

  async delete<T = any>(url: string, config?: AxiosRequestConfig): Promise<AxiosResponse<T>> {
    return this.client.delete<T>(url, config);
  }
}

export const api = new APIClient();
export default api;
