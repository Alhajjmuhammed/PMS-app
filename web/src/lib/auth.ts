import api from './api';

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  is_superuser?: boolean;
  is_active?: boolean;
  phone?: string;
  /** Language of the app: 'en' / 'sw'; '' = never chosen (the sign-in page's language). */
  language?: string;
  assigned_property?: {
    id: number;
    name: string;
    /** ISO code every amount of the property is shown in. */
    currency?: string;
    /** The hotel's clock, e.g. Africa/Dar_es_Salaam. */
    timezone?: string;
    /** MAINLAND, ZANZIBAR, OTHER; '' = not chosen yet. */
    location?: string;
  } | null;
  /** System admin without a chosen property: the places his hotels are in. */
  locations?: string[];
  mfa_enabled?: boolean;
  mfa_method?: string;
  /** Effective permission codes (implied ones included). Missing on old servers. */
  permissions?: string[];
  /** Modules switched on for the user's property. */
  modules?: string[];
  /** A restaurant is connected with the hotel (missing for every other hotel). */
  restaurant_link?: boolean;
  custom_role?: { id: number; name: string; base_role: string } | null;
  /** Hotel owner (ADMIN of his property). */
  is_property_admin?: boolean;
  /** Superuser. */
  is_system_admin?: boolean;
  /** The property chosen with X-Property-Id (system admin), else null. */
  acting_property?: { id: number; name: string } | null;
}

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface LoginResponse {
  access: string;
  refresh: string;
  user?: User;
  mfa_required?: boolean;
  mfa_method?: string;
  code_sent?: boolean;
  mfa_token?: string;
}

export interface MFASetupResponse {
  method: string;
  secret?: string;
  qr_code?: string;
  backup_codes: string[];
  message?: string;
}

export const authService = {
  // Login
  async login(credentials: LoginCredentials): Promise<LoginResponse> {
    const response = await api.post<any>('/api/v1/auth/login/', credentials);
    const data = response.data;

    // Backend returns { token, user } for normal login or { mfa_required, mfa_token } for MFA
    if (!data.mfa_required && data.token) {
      api.setAccessToken(data.token);
    }

    // Normalise to the shape the rest of the app expects
    return {
      access: data.token ?? '',
      refresh: '',
      user: data.user,
      mfa_required: data.mfa_required,
      mfa_method: data.mfa_method,
      code_sent: data.code_sent,
      mfa_token: data.mfa_token,
    };
  },

  // Complete MFA login with the temporary token from the login step
  async verifyMFALogin(mfa_token: string, mfa_code: string): Promise<void> {
    const response = await api.post<any>('/api/v1/auth/mfa/verify/', { mfa_token, mfa_code });
    const data = response.data;
    if (data.token) {
      api.setAccessToken(data.token);
    }
  },

  // Logout
  async logout(): Promise<void> {
    // Local logout only. The backend keeps ONE token per user (shared by the
    // mobile app and every other browser of that account), so revoking it here
    // would log the same account out everywhere - e.g. a shared front-desk
    // login on several PCs. Tokens still expire server-side after 24h idle.
    api.clearTokens();
    if (typeof window !== 'undefined') {
      window.location.href = '/login';
    }
  },

  // Get current user
  async getCurrentUser(): Promise<User> {
    const response = await api.get<User>('/api/v1/auth/me/');
    return response.data;
  },

  // MFA Setup
  async setupMFA(method: 'TOTP' | 'EMAIL' | 'SMS'): Promise<MFASetupResponse> {
    const response = await api.post<MFASetupResponse>('/api/v1/accounts/mfa/setup/', { method });
    return response.data;
  },

  // Enable MFA
  async enableMFA(code: string, method: string): Promise<{ message: string }> {
    const response = await api.post('/api/v1/accounts/mfa/enable/', { code, method });
    return response.data;
  },

  // Verify MFA Code
  async verifyMFA(code: string): Promise<{ message: string }> {
    const response = await api.post('/api/v1/accounts/mfa/verify/', { code });
    return response.data;
  },

  // Disable MFA
  async disableMFA(code: string): Promise<{ message: string }> {
    const response = await api.post('/api/v1/accounts/mfa/disable/', { code });
    return response.data;
  },

  // Get MFA Status
  async getMFAStatus(): Promise<{ mfa_enabled: boolean; mfa_method: string }> {
    const response = await api.get('/api/v1/accounts/mfa/status/');
    return response.data;
  },

  // Resend MFA Code
  async resendMFACode(): Promise<{ message: string }> {
    const response = await api.post('/api/v1/accounts/mfa/resend/');
    return response.data;
  },

  // Check if authenticated
  isAuthenticated(): boolean {
    return !!api.getAccessToken();
  },
};
