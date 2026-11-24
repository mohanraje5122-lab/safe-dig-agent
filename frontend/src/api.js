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
  /**
   * Send a multipart form and report upload progress (0-100).
   * Resolves with { ok, status, data } so callers can act on a refusal's details.
   */
  upload(path, form, onProgress) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `/api${path}`);
      if (getToken()) xhr.setRequestHeader("Authorization", `Bearer ${getToken()}`);
      xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100)); };
      xhr.onload = () => {
        if (xhr.status === 401) { setToken(null); window.location.assign("/login"); return; }
        let data = {};
        try { data = JSON.parse(xhr.responseText); } catch { /* a non-JSON error page */ }
        if (Array.isArray(data.detail)) data.detail = data.detail.map((d) => d.msg).join(", ");
        resolve({ ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, data });
      };
      xhr.onerror = () => reject(new Error("Network error: the upload did not reach the server."));
      xhr.send(form);
    });
  },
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
