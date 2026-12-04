import { useEffect, useState } from "react";

// fetch wrapper: JSON in/out, throws an Error with the backend's message on non-2xx.
export async function api(path, options = {}) {
  const res = await fetch(path, options);
  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  const body = isJson ? await res.json() : null;
  if (!res.ok) {
    const error = new Error(body?.detail || body?.answer || `Request failed (${res.status})`);
    error.status = res.status;
    throw error;
  }
  return body;
}

export function postJson(path, data) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
}

// Builds "?a=1&b=2" from an object, skipping empty values.
export function query(params) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") q.set(k, v);
  });
  const s = q.toString();
  return s ? `?${s}` : "";
}

// Loads `path` and reloads when it (or refreshKey) changes. Keeps the old data while reloading.
export function useApi(path, refreshKey = 0) {
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return undefined;
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path)
      .then((data) => !cancelled && setState({ data, error: null, loading: false }))
      .catch((error) => !cancelled && setState((s) => ({ data: s.data, error, loading: false })));
    return () => {
      cancelled = true;
    };
  }, [path, refreshKey, tick]);

  return { ...state, reload: () => setTick((t) => t + 1) };
}

export const pct = (part, whole) => (whole ? Math.round((100 * part) / whole) : 0);
