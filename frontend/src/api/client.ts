// One way to call the API: the token is added, the one error shape is unwrapped, and an expired
// or revoked session signs the user out everywhere at once (D-059).

import type { ApiErrorBody } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

let token: string | null = null;
const signedOutListeners = new Set<() => void>();

export function setToken(value: string | null): void {
  token = value;
}

/** Called when the API says the session is no longer valid (expired, or the user deactivated). */
export function onSignedOut(listener: () => void): () => void {
  signedOutListeners.add(listener);
  return () => signedOutListeners.delete(listener);
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH";
  json?: unknown;
  form?: FormData;
  signal?: AbortSignal;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const sent = token;
  if (sent) headers.Authorization = `Bearer ${sent}`;
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form; // the browser sets the multipart boundary
  }

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, { method: options.method ?? "GET", headers, body, signal: options.signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "network", "The server can't be reached. Check that it is running, then try again.");
  }

  if (response.ok) return (await response.json()) as T;

  let code = "error";
  let message = `The server answered ${response.status}.`;
  try {
    const parsed = (await response.json()) as ApiErrorBody;
    code = parsed.error.code;
    message = parsed.error.message;
  } catch {
    // not our error shape, e.g. a proxy error page; keep the generic message
  }
  // A refusal of a token we have since dropped (signed out, or someone else signed in while the
  // request was out) says nothing about the current session, so it signs no one out (D-061);
  // nor does a refusal when no token was sent, as there was no session to end (R22-01).
  if (response.status === 401 && code === "not_authenticated" && sent !== null && sent === token) {
    signedOutListeners.forEach((listener) => listener());
  }
  throw new ApiError(response.status, code, message);
}
