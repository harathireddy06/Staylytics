const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const TOKEN_STORAGE_KEY = "staylytics_auth_tokens";

let inMemoryTokens = loadStoredTokens();
let refreshPromise = null;

function loadStoredTokens() {
  try {
    const raw = sessionStorage.getItem(TOKEN_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveTokens(tokens) {
  inMemoryTokens = tokens
    ? {
        access_token: tokens.access_token,
        refresh_token: tokens.refresh_token,
      }
    : null;
  try {
    if (inMemoryTokens) {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(inMemoryTokens));
    } else {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore sessionStorage errors in restricted browser modes
  }
}

export function getStoredTokens() {
  return inMemoryTokens;
}

export function clearTokens() {
  saveTokens(null);
}

async function parseErrorMessage(response) {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
    if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
      return body.detail[0].msg;
    }
    return body?.error || `Request failed (${response.status})`;
  } catch {
    return `Request failed (${response.status})`;
  }
}

export async function refreshAccessToken() {
  if (refreshPromise) {
    return refreshPromise;
  }
  const current = getStoredTokens();
  refreshPromise = (async () => {
    const resp = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        refresh_token: current?.refresh_token || null,
      }),
    });
    if (!resp.ok) {
      clearTokens();
      throw new Error("Session expired. Please sign in again.");
    }
    const data = await resp.json();
    saveTokens(data);
    return data;
  })();

  try {
    return await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

export async function apiFetch(path, options = {}, retryOnUnauthorized = true) {
  const headers = new Headers(options.headers || {});
  const tokens = getStoredTokens();
  if (tokens?.access_token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${tokens.access_token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (response.status === 401 && retryOnUnauthorized && !path.startsWith("/auth/")) {
    try {
      await refreshAccessToken();
      return apiFetch(path, options, false);
    } catch (err) {
      clearTokens();
      throw err;
    }
  }

  if (!response.ok) {
    const msg = await parseErrorMessage(response);
    const error = new Error(msg);
    error.status = response.status;
    throw error;
  }

  if (response.status === 204) return null;
  return response.json();
}

export { API_BASE };
