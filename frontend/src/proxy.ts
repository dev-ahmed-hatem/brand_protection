import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { DEFAULT_LOCALE, LOCALES } from "@/i18n";
import { DEV_AS_HEADER, SESSION_COOKIE } from "@/lib/api";

/* Two jobs, both of them redirects.
 *
 * **Locale.** Every route lives under /[locale]. Anything that arrives
 * without one is redirected to the default, honouring Accept-Language when it
 * asks for Arabic. Locale lives in the path (not a cookie) so a link always
 * carries its language — which matters when a report or an escalation email
 * points someone at a specific screen.
 *
 * **Session.** The console and the portal need one, so a signed-out visitor
 * is sent to sign-in rather than to a page of error states.
 *
 * What the session check is not: authorisation. The cookie is not validated
 * here, no capability is checked, and nothing about a tenant is decided.
 * Every one of those is settled server-side on each API call, where the
 * session is loaded and the tenant bound — a holder of an expired or forged
 * cookie gets past this and then gets 401s from the API, which is the correct
 * outcome. Treating a cookie's existence as proof of anything would move the
 * decision to the one place in the system that cannot verify it.
 */

/** Path sections that require a session. */
const GUARDED = ["console", "portal"];

/* Development only: skip the session check, because the backend is treating
 * unauthenticated requests as a seeded user (DevAutoSignInMiddleware) and
 * there is no cookie to find. Without this the guard below would bounce
 * every page to sign-in even though the API would have answered it.
 *
 * Read from the environment rather than inferred from NODE_ENV, so turning it
 * off is deleting one line of .env.local rather than editing this file. It is
 * `NEXT_PUBLIC_` because middleware is bundled, and it decides nothing on its
 * own: with the backend's bypass off, pages reached this way get 401s from
 * the API, which is the correct outcome. */
const DEV_AUTH_BYPASS = process.env.NEXT_PUBLIC_DEV_AUTH_BYPASS === "1";

/* Development only: who the backend answers as, per URL section.
 *
 * The console is cross-tenant and the portal is one tenant's own view, so the
 * two surfaces need different identities — a single DEV_AUTH_USER on the
 * backend makes one of them reachable and sends the other to sign-in (or, for
 * the portal, to a 404, because an operator has no tenant). The section is
 * known here, so it travels as a request header and the backend's bypass uses
 * it in place of its own default.
 *
 * An empty value means "say nothing and let DEV_AUTH_USER decide", which is
 * what the console does: the seeded default is already an operator.
 */
const DEV_AS: Record<string, string> = {
  console: process.env.NEXT_PUBLIC_DEV_AUTH_CONSOLE_USER ?? "",
  portal: process.env.NEXT_PUBLIC_DEV_AUTH_PORTAL_USER ?? "hessa",
};

/** Pass the request through, telling the backend which surface asked. */
function withDevIdentity(request: NextRequest, section: string): NextResponse {
  const who = DEV_AS[section] ?? "";
  if (!who) return NextResponse.next();

  /* Headers set this way reach the render of *this* request, which a cookie
     would not — it would only arrive on the next one. */
  const headers = new Headers(request.headers);
  headers.set(DEV_AS_HEADER, who);
  return NextResponse.next({ request: { headers } });
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  const hasLocale = LOCALES.some(
    (l) => pathname === `/${l}` || pathname.startsWith(`/${l}/`),
  );

  if (!hasLocale) {
    const preferred = request.headers.get("accept-language")?.toLowerCase() ?? "";
    const locale = preferred.startsWith("ar") ? "ar" : DEFAULT_LOCALE;

    const url = request.nextUrl.clone();
    /* The bare root goes to the locale root, which decides for itself: a
       landing page for a signed-out visitor, and a redirect to the console or
       the portal for a signed-in one, by scope.
       It used to choose here, between `/console` and `/login`. Both were
       wrong. A signed-in *client* was sent to the console and bounced out by
       its layout, and a signed-out visitor was sent to a guarded page to be
       bounced to sign-in — two redirects in each case, to say the opposite
       things. The scope is not knowable here: this runs on a cookie whose
       contents it deliberately does not read. */
    url.pathname = pathname === "/" ? `/${locale}` : `/${locale}${pathname}`;
    return NextResponse.redirect(url);
  }

  const segments = pathname.split("/").filter(Boolean);
  const locale = segments[0] === "ar" ? "ar" : DEFAULT_LOCALE;
  const section = segments[1] ?? "";

  if (!GUARDED.includes(section)) return NextResponse.next();
  if (DEV_AUTH_BYPASS) return withDevIdentity(request, section);
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();

  /* Where they were going, so signing in can return them there. Only the
   * path from this origin travels, and it is validated again before being
   * used — a redirect target taken as given is an open redirect. */
  const url = request.nextUrl.clone();
  url.pathname = `/${locale}/login`;
  url.search = "";
  url.searchParams.set("from", `${pathname}${search}`);
  return NextResponse.redirect(url);
}

export const config = {
  /* Everything but Next's own assets, static files, and the API proxy —
   * which has to stay reachable while signed out, because that is where
   * signing in happens. */
  matcher: ["/((?!api/|_next|favicon.ico|.*\\.).*)"],
};
