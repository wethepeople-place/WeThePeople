import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import { getApiBaseUrl } from '../api/client';
import { browserSessionHeaders, getAccessToken, setAccessToken, setSessionViewer, withSessionLock } from '../api/browserSession';
import { setStoredProfileZip } from '../hooks/useProfileZip';

interface AuthUser {
  id: number;
  email: string;
  role: string;
  display_name?: string;
  username?: string;
  zip_code?: string;
  created_at?: string;
  email_verified?: boolean;
}

interface RegisterOptions {
  username?: string;
  displayName?: string;
  zipCode?: string;
  digestOptIn?: boolean;
  alertOptIn?: boolean;
}

interface AuthContextType {
  user: AuthUser | null;
  isAuthenticated: boolean;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  beginOAuth: (provider: 'google' | 'github', next?: string) => void;
  completeOAuth: () => Promise<void>;
  register: (email: string, password: string, options?: RegisterOptions) => Promise<void>;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  /**
   * Drop-in replacement for fetch() that auto-attaches the access token,
   * transparently refreshes once on a 401, and forces re-login if the
   * refresh fails. Components don't need to thread tokens manually and
   * a single transient 401 won't silently log the user out.
   */
  authedFetch: (input: RequestInfo, init?: RequestInit) => Promise<Response>;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be inside AuthProvider');
  return ctx;
}

const API = getApiBaseUrl();
const ACCESS_KEY = 'wtp_access_token';
const REFRESH_KEY = 'wtp_refresh_token';
const SIGNED_OUT_KEY = 'wtp_signed_out';
const SESSION_CHANGE_KEY = 'wtp_session_change';

function clearLegacyTokens() {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

// Rotate the HttpOnly cookie, or exchange a legacy stored token once.
async function tryRefreshTokens(): Promise<string | null> {
  return withSessionLock(async () => {
    if (localStorage.getItem(SIGNED_OUT_KEY) === '1') return null;
    const legacyRefresh = localStorage.getItem(REFRESH_KEY);
    const r = await fetch(`${API}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...browserSessionHeaders },
      credentials: 'include',
      body: JSON.stringify(legacyRefresh ? { refresh_token: legacyRefresh } : {}),
    });
    if (r.status === 401) {
      clearLegacyTokens();
      return null;
    }
    if (!r.ok) throw new Error(`Session refresh failed (${r.status})`);
    const data = await r.json();
    if (typeof data.access_token !== 'string' || !data.access_token || data.refresh_token) {
      throw new Error('The server did not establish a browser session');
    }
    if (localStorage.getItem(SIGNED_OUT_KEY) === '1') return null;
    clearLegacyTokens();
    setAccessToken(data.access_token);
    return data.access_token;
  });
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const hasUser = Boolean(user);
  const [loading, setLoading] = useState(true);
  // Track an in-flight refresh so concurrent 401s don't fire N refresh calls.
  const refreshInflight = useRef<Promise<string | null> | null>(null);

  const clearTokens = useCallback(() => {
    clearLegacyTokens();
    setAccessToken(null);
    setSessionViewer(null);
    setUser(null);
    setStoredProfileZip('');
  }, []);

  // Coalesce concurrent refreshes into a single network call.
  const refreshOnce = useCallback(async (): Promise<string | null> => {
    if (refreshInflight.current) return refreshInflight.current;
    const promise = tryRefreshTokens().finally(() => {
      refreshInflight.current = null;
    });
    refreshInflight.current = promise;
    return promise;
  }, []);

  const fetchMe = useCallback(async () => {
    if (localStorage.getItem(SIGNED_OUT_KEY) === '1') {
      clearTokens();
      setLoading(false);
      return;
    }

    const callMe = async (bearer: string | null): Promise<Response> => {
      const headers: HeadersInit = {};
      if (bearer) headers.Authorization = `Bearer ${bearer}`;
      return fetch(`${API}/auth/me`, {
        headers,
        credentials: 'include',
      });
    };

    try {
      const migrated = localStorage.getItem(REFRESH_KEY) ? await refreshOnce() : null;
      const token = migrated || getAccessToken() || localStorage.getItem(ACCESS_KEY);
      localStorage.removeItem(ACCESS_KEY);
      let r = await callMe(token);

      // Only attempt refresh on a confirmed 401. Network errors and 5xx
      // responses are transient and should NOT clear tokens — that was
      // the bug behind silent logouts after a single hiccup.
      if (r.status === 401) {
        const fresh = await refreshOnce();
        if (fresh) {
          r = await callMe(fresh);
        } else {
          clearTokens();
          setLoading(false);
          return;
        }
      }

      if (r.ok) {
        const data = await r.json();
        if (localStorage.getItem(SIGNED_OUT_KEY) === '1') {
          setLoading(false);
          return;
        }
        if (token && !getAccessToken()) setAccessToken(token);
        setSessionViewer(data.id);
        setUser({
          id: data.id,
          email: data.email,
          role: data.role,
          display_name: data.display_name,
          username: data.username,
          zip_code: data.zip_code,
          created_at: data.created_at,
          email_verified: data.email_verified,
        });
        setStoredProfileZip(data.zip_code);
      } else if (r.status === 401) {
        // Refresh succeeded yet still 401 — token is genuinely revoked.
        clearTokens();
      } else if (r.status === 403) {
        // Authenticated but forbidden (banned account, role demoted,
        // etc.). Don't clear tokens — but make the state distinguishable
        // from "logged out" so the UI can surface a banner instead of
        // showing the public Sign-up button.
        console.warn('[AuthContext] /auth/me 403 — account is forbidden, not unauthenticated');
        // Leave tokens; leave user null. The next call gets the same
        // 403 and the auth-required pages will redirect to /login,
        // which is the right experience for a denied account.
      } else {
        // 5xx or unexpected — keep tokens, surface to console.
        console.warn('[AuthContext] /auth/me unexpected status:', r.status);
      }
    } catch (err) {
      // Network failure during fetchMe: keep tokens. The next request
      // will retry; we don't want a flaky connection to log the user out.
      console.warn('[AuthContext] fetchMe network error:', err);
    }
    setLoading(false);
  }, [clearTokens, refreshOnce]);

  useEffect(() => { fetchMe(); }, [fetchMe]);

  // Synchronize login and logout without putting tokens in storage.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key !== SESSION_CHANGE_KEY && e.key !== SIGNED_OUT_KEY) return;
      setAccessToken(null);
      setSessionViewer(null);
      fetchMe();
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [fetchMe]);

  const authedFetch = useCallback(async (input: RequestInfo, init: RequestInit = {}): Promise<Response> => {
    const buildInit = (bearer: string | null): RequestInit => {
      const headers = new Headers(init.headers || {});
      if (bearer && !headers.has('Authorization')) {
        headers.set('Authorization', `Bearer ${bearer}`);
      }
      return { ...init, credentials: init.credentials || 'include', headers };
    };

    const token = getAccessToken();
    let response = await fetch(input, buildInit(token));
    if (response.status === 401 && (token || hasUser)) {
      try {
        const fresh = await refreshOnce();
        if (fresh) {
          response = await fetch(input, buildInit(fresh));
        } else {
          clearTokens();
        }
      } catch (err) {
        console.warn('[AuthContext] refresh failed:', err);
      }
    }
    return response;
  }, [clearTokens, refreshOnce, hasUser]);

  // FastAPI's pydantic validation errors come back as
  // `{detail: [{loc, msg, type}, ...]}` — using `d.detail` directly
  // rendered as `[object Object]` in the login form. Render the first
  // message string when present; otherwise fall back to JSON.
  const formatDetail = (raw: unknown, fallback: string): string => {
    if (typeof raw === 'string') return raw;
    if (Array.isArray(raw) && raw.length > 0) {
      const first = raw[0];
      if (first && typeof first === 'object' && typeof (first as { msg?: string }).msg === 'string') {
        return (first as { msg: string }).msg;
      }
    }
    if (raw && typeof raw === 'object') {
      try { return JSON.stringify(raw); } catch { /* ignore */ }
    }
    return fallback;
  };

  const finishSignIn = async (data: { access_token?: string; refresh_token?: string }) => {
    if (!data.access_token || data.refresh_token) {
      throw new Error('The server did not establish a browser session');
    }
    clearLegacyTokens();
    setAccessToken(data.access_token);
    localStorage.removeItem(SIGNED_OUT_KEY);
    localStorage.setItem(SESSION_CHANGE_KEY, String(Date.now()));
    await fetchMe();
  };

  const login = async (email: string, password: string) => {
    const cleanEmail = email.trim().toLowerCase();
    const r = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...browserSessionHeaders },
      credentials: 'include',
      body: JSON.stringify({ email: cleanEmail, password }),
    });
    if (!r.ok) {
      const d = await r.json().catch((err) => {
        console.warn('[AuthContext] login error body parse failed:', err);
        return { detail: 'Login failed' };
      });
      throw new Error(formatDetail(d?.detail, 'Login failed'));
    }
    await finishSignIn(await r.json());
  };

  const beginOAuth = (provider: 'google' | 'github', next?: string) => {
    const params = new URLSearchParams();
    if (next) params.set('next', next);
    const query = params.toString();
    window.location.assign(`${API}/auth/oauth/${provider}/start${query ? `?${query}` : ''}`);
  };

  const completeOAuth = async () => {
    const r = await fetch(`${API}/auth/oauth/exchange`, {
      method: 'POST',
      credentials: 'include',
      headers: browserSessionHeaders,
    });
    if (!r.ok) {
      const d = await r.json().catch(() => ({ detail: 'Social sign-in could not be completed' }));
      throw new Error(formatDetail(d?.detail, 'Social sign-in could not be completed'));
    }
    await finishSignIn(await r.json());
  };

  const register = async (email: string, password: string, options: RegisterOptions = {}) => {
    const cleanEmail = email.trim().toLowerCase();
    const body: Record<string, unknown> = {
      email: cleanEmail,
      password,
      username: options.username,
      display_name: options.displayName,
    };
    if (options.zipCode) body.zip_code = options.zipCode;
    if (options.digestOptIn !== undefined) body.digest_opt_in = options.digestOptIn;
    if (options.alertOptIn !== undefined) body.alert_opt_in = options.alertOptIn;

    const r = await fetch(`${API}/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      const d = await r.json().catch((err) => {
        console.warn('[AuthContext] register error body parse failed:', err);
        return { detail: 'Registration failed' };
      });
      throw new Error(formatDetail(d?.detail, 'Registration failed'));
    }
    await login(cleanEmail, password);
  };

  const logout = async () => {
    // Suppress cookie restoration immediately so another render or tab cannot
    // sign the user straight back in while the server clears its HttpOnly
    // session cookie.
    localStorage.setItem(SIGNED_OUT_KEY, '1');
    clearTokens();
    try {
      await withSessionLock(() => fetch(`${API}/auth/logout`, {
        method: 'POST',
        credentials: 'include',
        headers: browserSessionHeaders,
      }));
    } catch (err) {
      console.warn('[AuthContext] logout request failed:', err);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        loading,
        login,
        beginOAuth,
        completeOAuth,
        register,
        refresh: fetchMe,
        logout,
        authedFetch,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
