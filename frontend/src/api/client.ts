export class ApiError extends Error {
  status: number;
  fieldErrors: Record<string, string>;

  constructor(status: number, message: string, fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';

/** Sent on every request. Browsers won't attach custom headers cross-site without a
 * CORS preflight the server rejects, so the API treats it as proof of same-site origin. */
const CLIENT_HEADER = { 'X-Requested-With': 'chaincast' };

type SessionListener = () => void;
let onSessionExpired: SessionListener | null = null;

/** Called when the server says the session is gone (expired, signed out elsewhere, removed). */
export function setSessionExpiredHandler(listener: SessionListener | null): void {
  onSessionExpired = listener;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams();
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
    }
  }
  const qs = params.toString();
  return `${BASE}${path}${qs ? `?${qs}` : ''}`;
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  const fieldErrors: Record<string, string> = {};
  try {
    const body = await res.json();
    if (typeof body.detail === 'string') message = body.detail;
    if (Array.isArray(body.errors)) {
      for (const e of body.errors) if (e.field) fieldErrors[e.field] = e.message;
    }
  } catch {
    /* non-JSON error body */
  }
  if (res.status >= 500) message = 'The server ran into a problem. Please try again.';
  return new ApiError(res.status, message, fieldErrors);
}

export async function request<T>(
  method: string,
  path: string,
  options: { query?: Query; body?: unknown; signal?: AbortSignal; form?: FormData } = {},
): Promise<T> {
  let res: Response;
  try {
    res = await fetch(buildUrl(path, options.query), {
      method,
      signal: options.signal,
      credentials: 'same-origin',
      headers: options.body !== undefined ? { ...CLIENT_HEADER, 'Content-Type': 'application/json' } : CLIENT_HEADER,
      body: options.form ?? (options.body !== undefined ? JSON.stringify(options.body) : undefined),
    });
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err;
    throw new ApiError(0, 'Cannot reach the server. Check your connection and try again.');
  }
  if (!res.ok) {
    const error = await parseError(res);
    if (res.status === 401 && !path.startsWith('/api/auth/')) onSessionExpired?.();
    throw error;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>('GET', path, { query, signal }),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, { body }),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, { body }),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, { body }),
  del: (path: string) => request<void>('DELETE', path),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, { form }),
};
