/* Same-origin proxy to the Django API.
 *
 * Every request the *browser* makes goes through here. Server components call
 * Django directly (see `lib/api.ts`), so this exists for one reason: keeping
 * the session and CSRF cookies first-party.
 *
 * Authentication is Django's session cookie. If the browser talked to Django
 * on another origin, that cookie would be third-party — which modern browsers
 * increasingly refuse to store or send, and which would make `Set-Cookie` on
 * sign-in silently do nothing. Proxying through this origin means the cookie
 * is set by the site the user is looking at, so it behaves like any
 * first-party session cookie and can genuinely be revoked server-side.
 *
 * The handler is deliberately thin. It forwards cookies, the CSRF header and
 * the body; it passes `Set-Cookie` back; it does not interpret payloads,
 * because an API gateway that understands the payload is one that has to be
 * kept in step with it.
 */

import { BACKEND_URL } from "@/lib/api";

/* No route segment config: this reads the request's own cookies and headers
 * on every call, which under Cache Components is already enough to keep it
 * out of any cache — and `dynamic` is rejected outright alongside that flag. */

/** Hop-by-hop and length headers, which must not be copied through a proxy. */
const SKIP_REQUEST_HEADERS = new Set([
  "host",
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "proxy-authorization",
  "proxy-connection",
  "te",
  "trailer",
  "content-length",
  "accept-encoding",
]);

const SKIP_RESPONSE_HEADERS = new Set([
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "content-encoding",
  "content-length",
]);

async function proxy(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  const incoming = new URL(request.url);
  const target = `${BACKEND_URL}/api/v1/${path.join("/")}${incoming.search}`;

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!SKIP_REQUEST_HEADERS.has(key.toLowerCase())) headers.set(key, value);
  });

  /* Django checks the Origin header against CSRF_TRUSTED_ORIGINS on an unsafe
   * request. The browser sent this origin, and that is the one Django should
   * be told about — not the backend's own. */
  headers.set("X-Forwarded-Host", incoming.host);
  headers.set("X-Forwarded-Proto", incoming.protocol.replace(":", ""));

  const hasBody = !["GET", "HEAD"].includes(request.method);

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch (error) {
    /* The backend is not running or not reachable. Answered in the same error
     * envelope the API uses, so the client has one shape to handle rather
     * than a proxy failure that looks nothing like an API failure. */
    return Response.json(
      {
        code: "backend_unreachable",
        message:
          "The API is not responding. If you are running this locally, " +
          "start the backend with `python manage.py runserver`.",
        messageAr: "لا تتوفر الخدمة. تأكد من تشغيل الخادم الخلفي.",
        detail: { target, cause: String(error) },
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!SKIP_RESPONSE_HEADERS.has(key.toLowerCase())) responseHeaders.set(key, value);
  });

  /* `Set-Cookie` can appear more than once — a sign-in sets both the session
   * and the CSRF cookie — and `Headers.forEach` collapses repeats into one
   * comma-joined value, which browsers then parse wrongly. `getSetCookie`
   * returns them separately, which is the whole reason it exists. */
  responseHeaders.delete("set-cookie");
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("set-cookie", cookie);
  }

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
