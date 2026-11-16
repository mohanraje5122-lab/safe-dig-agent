const TOKEN_KEY = "safedig.token";

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (token) => (token ? sessionStorage.setItem(TOKEN_KEY, token) : sessionStorage.removeItem(TOKEN_KEY));

async function request(method, path, body) {
  const headers = {};
  if (getToken()) headers.Authorization = `Bearer ${getToken()}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  if (response.status === 401 && path !== "/auth/login") {
    setToken(null);
    window.location.assign("/login");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(", ") : data.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.json();
}

export const api = {
  get: (path) => request("GET", path),
  post: (path, body = {}) => request("POST", path, body),
  put: (path, body) => request("PUT", path, body),
  del: (path) => request("DELETE", path),
  /** PDFs need the auth header, so they load as a blob rather than a plain link. */
  async blobUrl(path) {
    const response = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!response.ok) throw new Error("Could not load the document.");
    return URL.createObjectURL(await response.blob());
  },
};

export const query = (params) => {
  const search = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v !== null && v !== undefined));
  return search.toString() ? `?${search}` : "";
};
