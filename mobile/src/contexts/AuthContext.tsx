import React, { createContext, useContext, useState, useEffect } from 'react';
import * as SecureStore from 'expo-secure-store';
import { useQueryClient } from '@tanstack/react-query';
import { authApi } from '../services/api';
import { TOKEN_KEY, REFRESH_TOKEN_KEY } from '../config/env';
import { authEvents } from '../utils/authEvents';
import { isSessionInvalidError } from '../utils/authEndpoints';

// Last known profile, so a cold start while offline / on a server error keeps
// the user signed in instead of throwing the session away.
// (SecureStore keys: alphanumerics, '.', '-', '_' only.)
const PROFILE_KEY = 'pms_user_profile';

const saveProfile = (user: any) => {
  if (!user) return Promise.resolve();
  const { id, email, first_name, last_name, role, assigned_property } = user;
  return SecureStore.setItemAsync(
    PROFILE_KEY,
    JSON.stringify({ id, email, first_name, last_name, role, assigned_property: assigned_property ?? null }),
  ).catch(() => null);
};

const clearStoredAuth = async () => {
  await SecureStore.deleteItemAsync(TOKEN_KEY).catch(() => null);
  await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY).catch(() => null);
  await SecureStore.deleteItemAsync(PROFILE_KEY).catch(() => null);
};

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  assigned_property?: { id: number; name: string } | null;
}

export interface MFAPending {
  mfa_token: string;
  mfa_method: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  mfaPending: MFAPending | null;
  login: (email: string, password: string) => Promise<void>;
  completeMFALogin: (mfa_token: string, mfa_code: string) => Promise<void>;
  /** Leave the MFA step and go back to the Login screen. */
  cancelMFA: () => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [mfaPending, setMfaPending] = useState<MFAPending | null>(null);
  const queryClient = useQueryClient();

  useEffect(() => {
    // Register before loading so a 401 from the profile call is handled
    authEvents.onUnauthorized(() => {
      clearStoredAuth();
      // Drop cached server data so the next user never sees the previous
      // user's (or property's) data
      queryClient.clear();
      setToken(null);
      setUser(null);
      setMfaPending(null);
    });
    loadStoredAuth();
  }, []);

  const loadStoredAuth = async () => {
    let storedToken: string | null = null;
    try {
      storedToken = await SecureStore.getItemAsync(TOKEN_KEY);
      if (storedToken) {
        setToken(storedToken);
        const response = await authApi.getProfile();
        setUser(response.data);
        saveProfile(response.data);
      }
    } catch (error) {
      console.error('Error loading auth:', error);
      if (isSessionInvalidError(error)) {
        // Token rejected by the server - the session is really over
        await clearStoredAuth();
        setToken(null);
        setUser(null);
      } else if (storedToken) {
        // Offline / timeout / 5xx: keep the token and fall back to the last
        // known profile; requests will re-validate the token when online.
        try {
          const cached = await SecureStore.getItemAsync(PROFILE_KEY);
          if (cached) setUser(JSON.parse(cached));
        } catch {
          // no usable cached profile - user will see Login, token is kept
        }
      }
    } finally {
      setIsLoading(false);
    }
  };

  const login = async (email: string, password: string) => {
    const response = await authApi.login(email, password);
    const data = response.data;

    // MFA required — store pending state and wait for code
    if (data.mfa_required) {
      setMfaPending({ mfa_token: data.mfa_token, mfa_method: data.mfa_method });
      return;
    }

    const accessToken = data.access || data.token;
    if (!accessToken) throw new Error('No access token received');

    await SecureStore.setItemAsync(TOKEN_KEY, accessToken);
    if (data.refresh) {
      await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, data.refresh);
    }
    queryClient.clear();
    saveProfile(data.user);
    setToken(accessToken);
    setUser(data.user ?? null);
  };

  const completeMFALogin = async (mfa_token: string, mfa_code: string) => {
    const response = await authApi.verifyMFA(mfa_token, mfa_code);
    const data = response.data;

    const accessToken = data.access || data.token;
    if (!accessToken) throw new Error('No access token received');

    await SecureStore.setItemAsync(TOKEN_KEY, accessToken);
    if (data.refresh) {
      await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, data.refresh);
    }
    queryClient.clear();
    saveProfile(data.user);
    setMfaPending(null);
    setToken(accessToken);
    setUser(data.user ?? null);
  };

  const cancelMFA = () => setMfaPending(null);

  const logout = async () => {
    try {
      await authApi.logout();
    } catch (error) {
      console.error('Logout error:', error);
    } finally {
      await clearStoredAuth();
      // Clear react-query cache so the next user on this device starts clean
      queryClient.clear();
      setToken(null);
      setUser(null);
      setMfaPending(null);
    }
  };

  return (
    <AuthContext.Provider value={{ user, token, isLoading, mfaPending, login, completeMFALogin, cancelMFA, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
