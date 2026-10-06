"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { logout as signOut, whoAmI, type User } from "@/lib/api";

type AuthState = {
  user: User | null;
  loading: boolean;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
};

const Auth = createContext<AuthState>({
  user: null,
  loading: true,
  refresh: async () => {},
  signOut: async () => {},
});

/**
 * Who is reading, for the whole app.
 *
 * The session lives in an httpOnly cookie, so this cannot read it — it asks the
 * server instead. Being signed out is an ordinary state, not an error: everything
 * except history and favourites works either way.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setUser(await whoAmI());
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <Auth.Provider
      value={{
        user,
        loading,
        refresh,
        signOut: async () => {
          await signOut().catch(() => {});
          setUser(null);
        },
      }}
    >
      {children}
    </Auth.Provider>
  );
}

export const useAuth = () => useContext(Auth);
