// Environment configuration
// Optional: set EXPO_PUBLIC_API_BASE_URL in .env to point at another server,
// e.g. a local backend: EXPO_PUBLIC_API_BASE_URL=http://192.168.1.100:8000
// Without it the app uses the live EasyFix PMS API.

// Live EasyFix PMS API, used when EXPO_PUBLIC_API_BASE_URL is not set
const DEFAULT_API_BASE_URL = 'https://pmsapi.easyfixsoft.com';

const getApiBaseUrl = (): string => {
  const envApiBase = (process.env.EXPO_PUBLIC_API_BASE_URL || '').trim().replace(/\/+$/, '');

  if (envApiBase) {
    // Release builds must talk to the API over HTTPS
    if (!__DEV__ && !envApiBase.startsWith('https://')) {
      console.warn('EXPO_PUBLIC_API_BASE_URL is not HTTPS; using the default API instead.');
      return DEFAULT_API_BASE_URL;
    }
    return envApiBase;
  }

  return DEFAULT_API_BASE_URL;
};

const API_BASE_URL = getApiBaseUrl();

export const ENV = {
  development: {
    API_URL: `${API_BASE_URL}/api/v1`,
    API_BASE_URL: API_BASE_URL,
    IS_DEV: true,
  },
  production: {
    API_URL: `${API_BASE_URL}/api/v1`,
    API_BASE_URL: API_BASE_URL,
    IS_DEV: false,
  },
};

// Determine environment
const getEnvironment = () => {
  return __DEV__ ? ENV.development : ENV.production;
};

export const config = getEnvironment();
export const API_URL = config.API_URL;
export { API_BASE_URL };

// Timeout settings
export const REQUEST_TIMEOUT = 30000; // 30 seconds

// Token storage keys (SecureStore only allows alphanumeric, dots, dashes, underscores)
export const TOKEN_KEY = 'pms_token';
export const REFRESH_TOKEN_KEY = 'pms_refresh_token';
export const USER_KEY = '@pms_user';

// Token refresh settings
export const TOKEN_REFRESH_THRESHOLD = 5 * 60 * 1000; // Refresh 5 minutes before expiry
