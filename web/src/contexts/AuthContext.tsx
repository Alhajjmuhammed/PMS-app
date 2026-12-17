'use client';

import React, {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, ReactNode,
} from 'react';
import { useRouter } from 'next/navigation';
import { authService, User } from '@/lib/auth';
import { setPropertyCurrency } from '@/lib/format';
import { setPropertyTimeZone } from '@/lib/dates';
import { Place, deviceLanguage, isLanguage, placeOf, setLanguage, setPlace } from '@/lib/i18n';
import { storeMfaToken } from '@/lib/mfaCode';
import { PermissionCode, permissionsOf } from '@/lib/permissions';
import {
  ActingProperty, ACTING_PROPERTY_EVENT, getActingProperty, setActingProperty as storeActingProperty,
} from '@/lib/actingProperty';
import { PERMISSIONS_STALE_EVENT, apiErrorMessage, isBadPropertyError } from '@/lib/apiErrors';

/** Re-read /auth/me this often, and when the window gets focus (at most every FOCUS_MIN_MS). */
export const REFRESH_INTERVAL_MS = 3 * 60 * 1000;
const FOCUS_MIN_MS = 30 * 1000;

interface AuthContextType {
  user: User | null;
  loading: boolean;
  /** Why the account could not be read although somebody is signed in (no connection, server down). */
  problem: string;
  /** Effective permissions of the signed-in user (server list, or role defaults on an old server). */
  permissions: Set<PermissionCode>;
  can: (code: PermissionCode) => boolean;
  canAny: (...codes: PermissionCode[]) => boolean;
  isSystemAdmin: boolean;
  /** System admin: the property worked on (sent as X-Property-Id). Others: their own property. */
  actingProperty: ActingProperty | null;
  setActingProperty: (p: ActingProperty | null) => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState('');
  const [acting, setActing] = useState<ActingProperty | null>(null);
  const router = useRouter();
  const lastLoad = useRef(0);
  const userJson = useRef('');
  /** The sign-in this page was left with (see onPageShow). */
  const tokenSeen = useRef<string | null>(null);

  /**
   * Read /auth/me. A failed background refresh keeps the user signed in (a 401
   * is handled by lib/api.ts, which clears the token and goes to /login).
   */
  const loadUser = useCallback(async (background = false) => {
    lastLoad.current = Date.now();
    try {
      if (authService.isAuthenticated()) {
        let userData: User;
        try {
          userData = await authService.getCurrentUser();
        } catch (err) {
          // The stored property (X-Property-Id) no longer exists: the server answers
          // 400 bad_property. Forget the choice and ask once more without it,
          // instead of treating the user as signed out.
          if (!isBadPropertyError(err)) throw err;
          storeActingProperty(null);
          userData = await authService.getCurrentUser();
        }
        const superuser = !!(userData.is_superuser || userData.is_system_admin);
        if (!superuser && getActingProperty()) storeActingProperty(null);
        setPropertyCurrency(userData.assigned_property?.currency);
        setPropertyTimeZone(userData.assigned_property?.timezone);
        // a system admin looking at every hotel: words that fit all of them
        setPlace(userData.assigned_property ? userData.assigned_property.location as Place : placeOf(userData.locations ?? []));
        setLanguage(isLanguage(userData.language) ? userData.language : deviceLanguage());
        // Keep the same object when nothing changed (no needless re-renders / refetches).
        const json = JSON.stringify(userData);
        if (json !== userJson.current) {
          userJson.current = json;
          setUser(userData);
        }
        setActing(superuser ? getActingProperty() : null);
        setProblem('');
      } else {
        userJson.current = '';
        setUser(null);
      }
    } catch (error: any) {
      if (!background || error?.response?.status === 401) {
        userJson.current = '';
        setUser(null);
        // Still signed in (the token is there): say what is wrong instead of asking for the password.
        setProblem(authService.isAuthenticated() ? apiErrorMessage(error) : '');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUser();
  }, [loadUser]);

  // Changes of permissions apply without a reload.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onFocus = () => {
      if (Date.now() - lastLoad.current > FOCUS_MIN_MS) loadUser(true);
    };
    let staleTimer: ReturnType<typeof setTimeout> | null = null;
    const onStale = () => {
      if (staleTimer) return;
      staleTimer = setTimeout(() => {
        staleTimer = null;
        loadUser(true);
      }, 1500);
    };
    // Another tab signed out, or signed in as somebody else: this one must not go on as before.
    const onStorage = (e: StorageEvent) => {
      if (e.key !== 'access_token' && e.key !== null) return;
      const token = localStorage.getItem('access_token');
      if (e.key !== null && token === e.oldValue) return;
      if (!token) window.location.href = '/login';
      else if (window.location.pathname !== '/login') window.location.reload();
    };
    // Back button after signing out: the browser may bring a whole page back from its memory, with the
    // guests and bills on it. Hide it and go to sign in; another account signed in since: load again.
    const onPageShow = (e: PageTransitionEvent) => {
      if (!e.persisted) return;
      const token = localStorage.getItem('access_token');
      const open = window.location.pathname.startsWith('/login');
      if (open ? !token : token && token === tokenSeen.current) return;
      document.documentElement.style.visibility = 'hidden';
      if (token) window.location.reload();
      else window.location.replace('/login');
    };
    const onPageHide = () => { tokenSeen.current = localStorage.getItem('access_token') ?? tokenSeen.current; };
    const onActing = () => setActing(getActingProperty());
    const interval = setInterval(() => {
      if (document.visibilityState !== 'hidden') loadUser(true);
    }, REFRESH_INTERVAL_MS);
    window.addEventListener('focus', onFocus);
    window.addEventListener(PERMISSIONS_STALE_EVENT, onStale);
    window.addEventListener('storage', onStorage);
    window.addEventListener(ACTING_PROPERTY_EVENT, onActing);
    window.addEventListener('pageshow', onPageShow);
    window.addEventListener('pagehide', onPageHide);
    return () => {
      clearInterval(interval);
      if (staleTimer) clearTimeout(staleTimer);
      window.removeEventListener('focus', onFocus);
      window.removeEventListener(PERMISSIONS_STALE_EVENT, onStale);
      window.removeEventListener('storage', onStorage);
      window.removeEventListener(ACTING_PROPERTY_EVENT, onActing);
      window.removeEventListener('pageshow', onPageShow);
      window.removeEventListener('pagehide', onPageHide);
    };
  }, [loadUser]);

  const login = async (email: string, password: string) => {
    // A new sign-in never inherits another account's property choice.
    storeActingProperty(null);
    const response = await authService.login({ email, password });
    if (response.mfa_required) {
      // Redirect to MFA verification page. The temp token goes via
      // sessionStorage, not the URL (history / logs / Referer).
      storeMfaToken(response.mfa_token ?? '');
      router.push(`/login/mfa?method=${encodeURIComponent(response.mfa_method ?? '')}${response.code_sent === false ? '&sent=0' : ''}`);
    } else {
      await loadUser();
      router.push('/dashboard');
    }
  };

  const logout = async () => {
    await authService.logout();
    userJson.current = '';
    setUser(null);
    setPlace('');
    setLanguage(deviceLanguage());
    router.push('/login');
  };

  const refreshUser = useCallback(async () => {
    await loadUser(true);
  }, [loadUser]);

  const setActingProperty = useCallback(async (p: ActingProperty | null) => {
    // Until /auth/me answers: numbers without a currency, not the previous property's.
    setPropertyCurrency(null);
    setPropertyTimeZone(null);
    storeActingProperty(p);
    setActing(p);
    await loadUser(true);
  }, [loadUser]);

  const permissions = useMemo(() => permissionsOf(user), [user]);
  const can = useCallback((code: PermissionCode) => permissions.has(code), [permissions]);
  const canAny = useCallback(
    (...codes: PermissionCode[]) => codes.some((c) => permissions.has(c)),
    [permissions],
  );
  const isSystemAdmin = !!(user?.is_superuser || user?.is_system_admin);
  const actingProperty = isSystemAdmin
    ? acting
    : (user?.assigned_property ? { id: user.assigned_property.id, name: user.assigned_property.name } : null);

  return (
    <AuthContext.Provider
      value={{
        user, loading, problem, permissions, can, canAny, isSystemAdmin, actingProperty, setActingProperty,
        login, logout, refreshUser,
      }}
    >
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

/** Permission helpers of the signed-in user: const { can, canAny } = usePermissions(). */
export function usePermissions() {
  const { permissions, can, canAny, isSystemAdmin } = useAuth();
  return { permissions, can, canAny, isSystemAdmin };
}

/** True when the signed-in user has the permission. */
export function useCan(code: PermissionCode): boolean {
  return useAuth().permissions.has(code);
}
