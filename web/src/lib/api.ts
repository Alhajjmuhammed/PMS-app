import axios, { AxiosInstance, AxiosRequestConfig, AxiosResponse } from 'axios';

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
        const token = this.getAccessToken();
        if (token) {
          config.headers.Authorization = `Token ${token}`;
        }
        return config;
      },
      (error) => Promise.reject(error)
    );

    // Response interceptor - Handle token refresh
    this.client.interceptors.response.use(
      (response) => response,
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
            window.location.href = '/login';
          }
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
