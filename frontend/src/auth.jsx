import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api.js";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(Boolean(getToken()));

  const refresh = useCallback(async () => {
    setUser(await api.get("/auth/me"));
  }, []);

  useEffect(() => {
    if (getToken()) refresh().catch(() => setToken(null)).finally(() => setLoading(false));
  }, [refresh]);

  const login = async (email, password) => {
    const { token } = await api.post("/auth/login", { email, password });
    setToken(token);
    await refresh();
  };
  const logout = () => {
    setToken(null);
    setUser(null);
  };
  const can = (permission) => Boolean(user?.permissions.includes(permission));

  return <AuthContext.Provider value={{ user, loading, login, logout, can, refresh }}>{children}</AuthContext.Provider>;
}
