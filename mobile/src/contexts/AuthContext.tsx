import React, { createContext, useContext, useState, useEffect, useLayoutEffect, useCallback, useRef } from 'react';
import { Alert, AppState } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import { useQueryClient } from '@tanstack/react-query';
import { authApi } from '../services/api';
import { unregisterFromPushNotifications } from '../services/notifications';
import { TOKEN_KEY, REFRESH_TOKEN_KEY } from '../config/env';
import { authEvents, throttle } from '../utils/authEvents';
import { isSessionInvalidError, errorStatus } from '../utils/authEndpoints';
import { getActingPropertyId, loadActingPropertyId, setActingPropertyId } from '../utils/actingProperty';
import { isSystemAdmin, type PermUser } from '../utils/permissions';
import { setPropertyCurrency } from '../utils/format';
import { setPropertyTimeZone } from '../utils/dates';
import { loadDeviceLanguage, setUserLanguage, t } from '../i18n';
import { createSessionGuard, mayApplyProfile } from '../utils/sessionGuard';

// Last known profile, so a cold start while offline / on a server error keeps
// the user signed in instead of throwing the session away.
// (SecureStore keys: alphanumerics, '.', '-', '_' only.)
const PROFILE_KEY = 'pms_user_profile';

/** After a 403, re-read /auth/me at most this often. */
export const FORBIDDEN_REFRESH_MS = 15 * 1000;

/** While the app is open, re-read /auth/me this often (an owner may have changed the role). */
export const PERMISSION_REFRESH_MS = 5 * 60 * 1000;

/** The profile fields the app keeps (incl. what the user may do). */
export const PROFILE_FIELDS = [
  'id', 'email', 'first_name', 'last_name', 'role', 'assigned_property', 'is_active', 'is_superuser',
  'permissions', 'modules', 'custom_role', 'is_property_admin', 'is_system_admin', 'acting_property', 'language',
] as const;

/** Keep only the known profile fields of a login / MFA / /auth/me user payload. */
export function pickProfile(data: any): User | null {
  if (!data || typeof data !== 'object') return null;
  const out: any = {};
  for (const key of PROFILE_FIELDS) {
    if (data[key] !== undefined) out[key] = data[key];
  }
  if (out.assigned_property === undefined) out.assigned_property = null;
  return out as User;
}

const saveProfile = (user: User | null) => {
  if (!user) return Promise.resolve();
  return SecureStore.setItemAsync(PROFILE_KEY, JSON.stringify(user)).catch(() => null);
};

const clearStoredAuth = async () => {
  await SecureStore.deleteItemAsync(TOKEN_KEY).catch(() => null);
  await SecureStore.deleteItemAsync(REFRESH_TOKEN_KEY).catch(() => null);
  await SecureStore.deleteItemAsync(PROFILE_KEY).catch(() => null);
  await setActingPropertyId(null);
};

export interface User extends PermUser {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: string;
  /** currency: ISO code every amount of the property is shown in. */
  assigned_property?: { id: number; name: string; currency?: string; timezone?: string } | null;
  /** Permission codes from the server (implied codes included). */
  permissions?: string[];
  /** Modules switched on for the user's property. */
  modules?: string[];
  custom_role?: { id: number; name: string; base_role: string } | null;
  is_property_admin?: boolean;
  is_system_admin?: boolean;
  /** 'en' / 'sw'; '' = never chosen (the sign-in screen's language). */
  language?: string;
  /** Property chosen by a system admin (X-Property-Id), else null. */
  acting_property?: { id: number; name: string } | null;
}

export interface MFAPending {
  mfa_token: string;
  mfa_method: string;
  code_sent?: boolean;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  mfaPending: MFAPending | null;
  /** The server ended the session (not the person): the sign-in screen says so. */
  ended: boolean;
  login: (email: string, password: string) => Promise<void>;
  completeMFALogin: (mfa_token: string, mfa_code: string) => Promise<void>;
  /** Leave the MFA step and go back to the Login screen. */
  cancelMFA: () => void;
  logout: () => Promise<void>;
  /** Re-read /auth/me (permissions may have changed). */
  refreshUser: () => Promise<void>;
  /** System admin: work on this property (null = none). */
  selectProperty: (propertyId: number | null) => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [mfaPending, setMfaPending] = useState<MFAPending | null>(null);
  const [ended, setEnded] = useState(false);
  const queryClient = useQueryClient();
  // Before the screens below render: the currency and clock of the property worked on.
  setPropertyCurrency(user?.assigned_property?.currency);
  setPropertyTimeZone(user?.assigned_property?.timezone);
  // His own language wins over the phone's; signed out: the phone's again.
  useLayoutEffect(() => { setUserLanguage(user?.language); }, [user?.language]);
  useEffect(() => { loadDeviceLanguage(); }, []);
  // Every sign-in / sign-out / 401 / property switch is a new session generation:
  // a profile read started in an older one is thrown away (utils/sessionGuard.ts).
  const session = useRef(createSessionGuard()).current;

  useEffect(() => {
    // Register before loading so a 401 from the profile call is handled
    authEvents.onUnauthorized(() => {
      session.bump();
      clearStoredAuth();
      unregisterFromPushNotifications(null);
      // Drop cached server data so the next user never sees the previous
      // user's (or property's) data
      queryClient.clear();
      setToken(null);
      setUser(null);
      setMfaPending(null);
      setEnded(true);
    });
    loadStoredAuth();
  }, []);

  /**
   * GET /auth/me. A system admin's stored property choice that the server no
   * longer knows (400 bad_property) is dropped and the call repeated.
   */
  const fetchProfile = async (): Promise<User | null> => {
    try {
      const response = await authApi.getProfile();
      return pickProfile(response.data);
    } catch (error: any) {
      // (api.ts may already have dropped the choice when it saw bad_property.)
      if (errorStatus(error) === 400 && (error?.code === 'bad_property' || getActingPropertyId())) {
        await setActingPropertyId(null);
        const response = await authApi.getProfile();
        return pickProfile(response.data);
      }
      throw error;
    }
  };

  const loadStoredAuth = async () => {
    let storedToken: string | null = null;
    const stillCurrent = session.capture();
    try {
      storedToken = await SecureStore.getItemAsync(TOKEN_KEY);
      if (storedToken) {
        setToken(storedToken);
        await loadActingPropertyId();
        const profile = await fetchProfile();
        if (!stillCurrent()) return;   // signed out (401) or in again meanwhile
        setUser(profile);
        saveProfile(profile);
      }
    } catch (error) {
      console.error('Error loading auth:', error);
      if (!stillCurrent()) {
        // signed out / in meanwhile: this answer is about a session that is over
      } else if (isSessionInvalidError(error)) {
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

  /** A new sign-in: forget the previous user's data and property choice. */
  const startSession = async (rawUser: any) => {
    session.bump();
    queryClient.clear();
    await setActingPropertyId(null);
    const profile = pickProfile(rawUser);
    saveProfile(profile);
    setUser(profile);
    setEnded(false);
  };

  const login = async (email: string, password: string) => {
    const response = await authApi.login(email, password);
    const data = response.data;

    // MFA required — store pending state and wait for code
    if (data.mfa_required) {
      setMfaPending({ mfa_token: data.mfa_token, mfa_method: data.mfa_method, code_sent: data.code_sent });
      return;
    }

    const accessToken = data.access || data.token;
    if (!accessToken) throw new Error('No access token received');

    await SecureStore.setItemAsync(TOKEN_KEY, accessToken);
    if (data.refresh) {
      await SecureStore.setItemAsync(REFRESH_TOKEN_KEY, data.refresh);
    }
    await startSession(data.user);
    setToken(accessToken);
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
    await startSession(data.user);
    setMfaPending(null);
    setToken(accessToken);
  };

  const cancelMFA = () => setMfaPending(null);

  const refreshing = useRef(false);
  const refreshUser = useCallback(async () => {
    if (refreshing.current) return;
    const stored = await SecureStore.getItemAsync(TOKEN_KEY).catch(() => null);
    if (!stored) return;
    refreshing.current = true;
    const asked = { generation: session.current(), actingPropertyId: getActingPropertyId() };
    try {
      const profile = await fetchProfile();
      // Thrown away when, meanwhile, the user signed out (or another one signed in), the
      // token was dropped (401), or the system admin switched property (selectProperty
      // reads the profile itself): the answer belongs to a session that is over.
      const hasToken = !!(await SecureStore.getItemAsync(TOKEN_KEY).catch(() => null));
      const now = { generation: session.current(), actingPropertyId: getActingPropertyId() };
      if (profile && mayApplyProfile(asked, now, hasToken)) {
        setUser(profile);
        saveProfile(profile);
      }
    } catch {
      // 401 is handled by the api interceptor (logout); offline etc. keeps the
      // current profile
    } finally {
      refreshing.current = false;
    }
  }, []);

  // Permissions can change on the server at any time: re-read them whenever
  // the app comes back to the foreground.
  useEffect(() => {
    const sub = AppState.addEventListener('change', (state) => {
      if (state === 'active') refreshUser();
    });
    return () => sub.remove();
  }, [refreshUser]);

  // ... and every few minutes while it stays open (new permissions show up without
  // a restart; taken-away ones also come back as 403s, see below).
  const signedIn = !!user;
  useEffect(() => {
    if (!signedIn) return undefined;
    const timer = setInterval(() => {
      if (AppState.currentState === 'active') refreshUser();
    }, PERMISSION_REFRESH_MS);
    return () => clearInterval(timer);
  }, [signedIn, refreshUser]);

  // A 403 anywhere: permissions may have changed on the server; re-read them
  // (at most every FORBIDDEN_REFRESH_MS). The chosen property vanished
  // (400 bad_property, api.ts already forgot it): clear its data and say so.
  useEffect(() => {
    authEvents.onForbidden(throttle(() => { refreshUser(); }, FORBIDDEN_REFRESH_MS));
    authEvents.onPropertyGone(() => {
      queryClient.clear();
      refreshUser();
      Alert.alert(t('Property not found'), t('The chosen property does not exist any more. Choose another one.'));
    });
    return () => {
      authEvents.onForbidden(null);
      authEvents.onPropertyGone(null);
    };
  }, [refreshUser]);

  /**
   * System admin: work on another property (null = none). The profile (acting
   * property, permissions) is read for the new property right away; when that fails
   * (offline, property gone) the previous choice is kept and the error is thrown
   * for the screen to show - the app never sends one property while showing another.
   */
  const selectProperty = async (propertyId: number | null) => {
    if (!isSystemAdmin(user)) return;
    const previous = getActingPropertyId();
    session.bump();
    const stillCurrent = session.capture();
    await setActingPropertyId(propertyId);
    // Everything cached belongs to the previous property
    queryClient.clear();
    try {
      const profile = await authApi.getProfile().then((r) => pickProfile(r.data));
      if (!stillCurrent()) return;   // signed out / switched again meanwhile
      if (profile) {
        setUser(profile);
        saveProfile(profile);
      }
    } catch (error) {
      if (stillCurrent()) {
        await setActingPropertyId(previous);
        queryClient.clear();
      }
      throw error;
    }
  };

  /**
   * Local logout only (like the web app). The server keeps ONE token per
   * account, shared by every device and browser of that account; POST
   * /auth/logout/ deletes it and so would sign the account out everywhere
   * (e.g. a shared front-desk login). The token still expires server-side.
   */
  const logout = async () => {
    session.bump();
    const endedToken = await SecureStore.getItemAsync(TOKEN_KEY).catch(() => null);
    await clearStoredAuth();
    // This phone gets no notifications of this person any more (in the background)
    unregisterFromPushNotifications(endedToken);
    // Clear react-query cache so the next user on this device starts clean
    queryClient.clear();
    setToken(null);
    setUser(null);
    setMfaPending(null);
    setEnded(false);
  };

  return (
    <AuthContext.Provider value={{
      user, token, isLoading, mfaPending, ended, login, completeMFALogin, cancelMFA, logout, refreshUser, selectProperty,
    }}>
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
