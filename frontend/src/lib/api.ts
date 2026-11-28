/* The HTTP client for /api/v1/.
 *
 * Authentication is Django's own session cookie, so the only thing this file
 * really has to get right is making sure that cookie travels — and that it
 * stays first-party, because a third-party cookie is a cookie a browser may
 * decide not to send.
 *
 * Two paths, for that reason:
 *
 *   · On the server (components, server actions) the request is made straight
 *     to Django, with the browser's cookies read from `next/headers` and
 *     forwarded. One hop, and the session is whoever is viewing the page.
 *
 *   · In the browser the request goes to `/api/v1/...` on this origin, where
 *     the catch-all route handler in `app/api/v1/[...path]/route.ts` proxies
 *     it to Django. Same-origin, so the session cookie and the CSRF cookie
 *     both behave like first-party cookies and `Set-Cookie` on sign-in lands
 *     where the browser will keep it.
 *
 * Every mutating request carries the CSRF token. Django's session auth is
 * cookie-based, so CSRF protection is not optional — django-ninja marks its
 * views csrf-exempt by default and the backend's session auth class turns that
 * back on deliberately.
 */

export const BACKEND_URL =
  process.env.BACKEND_URL ?? process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://127.0.0.1:8000";

const API_PREFIX = "/api/v1";

/** Cookie names, matching SESSION_COOKIE_NAME and CSRF_COOKIE_NAME. */
export const SESSION_COOKIE = "bp_session";
export const CSRF_COOKIE = "bp_csrftoken";
export const CSRF_HEADER = "X-CSRFToken";

/** Development only: which seeded identity the backend's auth bypass should
 *  answer as. Set per URL section by `src/proxy.ts` and forwarded below; the
 *  backend reads it only while DEBUG and DEV_AUTH_BYPASS are both on. */
export const DEV_AS_HEADER = "x-dev-as";

const MUTATING = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/** The error envelope every non-2xx response from the backend uses. */
export interface ApiErrorBody {
  code: string;
  message: string;
  messageAr?: string;
  field?: string | null;
  detail?: Record<string, unknown> | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly messageAr: string;
  readonly field: string | null;
  readonly detail: Record<string, unknown> | null;

  constructor(status: number, body: Partial<ApiErrorBody>) {
    super(body.message ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code ?? "error";
    this.messageAr = body.messageAr ?? "";
    this.field = body.field ?? null;
    this.detail = body.detail ?? null;
  }

  /** The message in the reader's language, falling back to English. */
  localised(locale: string): string {
    return locale === "ar" && this.messageAr ? this.messageAr : this.message;
  }

  get isUnauthenticated(): boolean {
    return (
      this.status === 401 ||
      this.code === "authentication_required" ||
      this.code === "session_expired"
    );
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  /** True when the session ended rather than the credentials being wrong. */
  get isSessionExpired(): boolean {
    return this.code === "session_expired";
  }
}

const isServer = typeof window === "undefined";

export interface ApiInit extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Query parameters. Undefined and null values are dropped. */
  query?: Record<string, unknown>;
  /** Return null on a 404 rather than throwing. */
  nullOn404?: boolean;
}

function buildPath(path: string, query?: Record<string, unknown>): string {
  const clean = path.startsWith("/") ? path : `/${path}`;
  if (!query) return clean;

  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    if (Array.isArray(value)) {
      // django-ninja reads a repeated key as a list, which is what the
      // multi-select filters (severities, states) send.
      for (const item of value) {
        if (item !== undefined && item !== null && item !== "") {
          search.append(key, String(item));
        }
      }
      continue;
    }
    search.set(key, String(value));
  }

  const rendered = search.toString();
  return rendered ? `${clean}?${rendered}` : clean;
}

/** Read a cookie in the browser. */
function browserCookie(name: string): string {
  if (isServer) return "";
  const match = document.cookie.match(
    new RegExp(`(?:^|; )${name.replace(/[.$?*|{}()[\]\\/+^]/g, "\\$&")}=([^;]*)`),
  );
  return match ? decodeURIComponent(match[1]) : "";
}

async function serverHeaders(): Promise<Record<string, string>> {
  /* Imported lazily and only on the server: `next/headers` throws if it is
   * reached from a client bundle, and a static import would pull it in. */
  const { cookies, headers: requestHeaders } = await import("next/headers");
  const store = await cookies();

  const cookieHeader = store
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");

  const headers: Record<string, string> = {};
  if (cookieHeader) headers.Cookie = cookieHeader;

  const csrf = store.get(CSRF_COOKIE)?.value;
  if (csrf) headers[CSRF_HEADER] = csrf;

  /* Carry the surface the browser asked for, so the development bypass can
   * answer the console as an operator and the portal as a tenant user. The
   * header is only ever present when `src/proxy.ts` put it there, and the
   * backend ignores it outside development. */
  const dev = (await requestHeaders()).get(DEV_AS_HEADER);
  if (dev) headers[DEV_AS_HEADER] = dev;

  return headers;
}

/**
 * Call the API.
 *
 * On the server this reads the viewer's cookies, which makes the calling
 * component dynamic — correct, because the answer depends on who is asking.
 * A page that rendered one tenant's cases from a cache and served them to
 * another would be the worst possible bug in this product.
 */
export async function api<T>(path: string, init: ApiInit = {}): Promise<T> {
  const { body, query, nullOn404, headers: extraHeaders, ...rest } = init;
  const method = (rest.method ?? "GET").toUpperCase();

  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    ...((extraHeaders as Record<string, string>) ?? {}),
  };

  let url: string;

  if (isServer) {
    url = `${BACKEND_URL}${API_PREFIX}${buildPath(path, query)}`;
    Object.assign(headers, await serverHeaders());
  } else {
    url = `${API_PREFIX}${buildPath(path, query)}`;
    if (MUTATING.has(method)) {
      const csrf = browserCookie(CSRF_COOKIE);
      if (csrf) headers[CSRF_HEADER] = csrf;
    }
  }

  const response = await fetch(url, {
    ...rest,
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: isServer ? undefined : "include",
    /* Never cached. Everything here is per-viewer and per-tenant, and the
     * dashboard numbers are the kind of thing that must not be a minute old
     * on a screen somebody is making a decision from. */
    cache: "no-store",
  });

  if (response.status === 404 && nullOn404) return null as T;

  if (!response.ok) {
    let parsed: Partial<ApiErrorBody> = {};
    try {
      parsed = (await response.json()) as Partial<ApiErrorBody>;
    } catch {
      parsed = { message: response.statusText };
    }
    throw new ApiError(response.status, parsed);
  }

  if (response.status === 204) return undefined as T;

  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/* Convenience wrappers. They exist so a call site reads as the thing it is
 * doing rather than as a fetch with options. */

export function get<T>(path: string, query?: Record<string, unknown>): Promise<T> {
  return api<T>(path, { query });
}

export function getOrNull<T>(
  path: string,
  query?: Record<string, unknown>,
): Promise<T | null> {
  return api<T | null>(path, { query, nullOn404: true });
}

export function post<T>(path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
  return api<T>(path, { method: "POST", body, query });
}

export function patch<T>(path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
  return api<T>(path, { method: "PATCH", body, query });
}

export function put<T>(path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
  return api<T>(path, { method: "PUT", body, query });
}

export function del<T>(path: string, query?: Record<string, unknown>): Promise<T> {
  return api<T>(path, { method: "DELETE", query });
}

/**
 * A read that tolerates the backend being unreachable.
 *
 * Used for the parts of a screen that are decoration rather than content — a
 * trend sparkline, a health strip. A dashboard that renders nothing because
 * one tile could not load is worse than a dashboard with one empty tile, and
 * an authentication failure is still raised so it cannot be swallowed here.
 */
export async function softGet<T>(
  path: string,
  fallback: T,
  query?: Record<string, unknown>,
): Promise<T> {
  try {
    return await get<T>(path, query);
  } catch (error) {
    if (error instanceof ApiError && error.isUnauthenticated) throw error;
    return fallback;
  }
}

/** A paginated response, matching the Page schema on the backend. */
export interface Paged<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
