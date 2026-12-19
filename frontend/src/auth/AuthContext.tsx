import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { ApiError, api, setSessionExpiredHandler } from '../api/client';
import type { Me, Permission } from '../api/types';
import { setCurrency } from '../lib/format';

type Status = 'loading' | 'signed-out' | 'signed-in' | 'error';

interface AuthValue {
  status: Status;
  me: Me | null;
  /** Replace the session state with a fresh payload from the server. */
  setMe: (me: Me | null) => void;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
  can: (perm: Permission) => boolean;
}

const AuthContext = createContext<AuthValue | null>(null);

export const ROLE_LABEL = { owner: 'Owner', manager: 'Manager', staff: 'Staff' } as const;

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null>(null);
  const [status, setStatus] = useState<Status>('loading');

  const setMe = useCallback((next: Me | null) => {
    if (next?.business) setCurrency(next.business.currency.code, next.business.country);
    setMeState(next);
    setStatus(next ? 'signed-in' : 'signed-out');
  }, []);

  const refresh = useCallback(async () => {
    try {
      setMe(await api.get<Me>('/api/auth/me'));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setMe(null);
      else setStatus('error');
    }
  }, [setMe]);

  useEffect(() => {
    void refresh();
    setSessionExpiredHandler(() => setMe(null));
    return () => setSessionExpiredHandler(null);
  }, [refresh, setMe]);

  const signOut = useCallback(async () => {
    try {
      await api.post('/api/auth/logout');
    } finally {
      setMe(null);
    }
  }, [setMe]);

  const value = useMemo<AuthValue>(
    () => ({ status, me, setMe, refresh, signOut, can: (perm) => !!me?.permissions.includes(perm) }),
    [status, me, setMe, refresh, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

/** Shorthand for permission checks in components. */
export function useCan(perm: Permission): boolean {
  return useAuth().can(perm);
}
