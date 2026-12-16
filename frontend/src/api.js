// One small wrapper around fetch. The API answers errors as {"error": "..."};
// that message is what the page shows.

import { useCallback, useEffect, useState } from "react";
import { readViewerId } from "./viewer.js";

/** Headers for every request. X-Viewer-Id is the "Viewing as" person, so the
 *  API can refuse writes from someone who isn't in the group (decision 104).
 *  A membership check, not login. */
export function requestHeaders(hasBody, viewerId = readViewerId()) {
  const headers = {};
  if (hasBody) headers["Content-Type"] = "application/json";
  if (viewerId !== null) headers["X-Viewer-Id"] = String(viewerId);
  return headers;
}

/** body is sent as JSON; file (a File) is sent as is. */
export async function api(path, { method = "GET", body, file, signal } = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal,
      headers: file
        ? { ...requestHeaders(false), "Content-Type": file.type || "application/octet-stream" }
        : requestHeaders(body !== undefined),
      body: file ?? (body === undefined ? undefined : JSON.stringify(body)),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("We couldn't reach the app. Check that it's running, then try again.");
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    // not JSON: fall through to the status check
  }
  if (!response.ok) throw new Error(data?.error ?? `Something went wrong (error ${response.status}).`);
  return data;
}

/** GET a path; returns { data, error, loading, reload }. A null path waits. */
export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null, loading: path !== null });
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);

  useEffect(() => {
    if (path === null) return undefined;
    const controller = new AbortController();
    setState((s) => ({ ...s, error: null, loading: true }));
    api(path, { signal: controller.signal })
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((error) => {
        if (error.name !== "AbortError") setState({ data: null, error: error.message, loading: false });
      });
    return () => controller.abort();
  }, [path, attempt]);

  return { ...state, reload };
}
