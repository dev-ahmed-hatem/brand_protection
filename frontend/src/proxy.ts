import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { DEFAULT_LOCALE, LOCALES } from "@/i18n";
import { SESSION_COOKIE } from "@/lib/api";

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

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  const hasLocale = LOCALES.some(
    (l) => pathname === `/${l}` || pathname.startsWith(`/${l}/`),
  );

  if (!hasLocale) {
    const preferred = request.headers.get("accept-language")?.toLowerCase() ?? "";
    const locale = preferred.startsWith("ar") ? "ar" : DEFAULT_LOCALE;

    const url = request.nextUrl.clone();
    /* The bare root goes to the console, or to sign-in when there is no
       session — landing a signed-out visitor on a guarded page only to
       bounce them again is two redirects to say one thing. */
    const landing = request.cookies.has(SESSION_COOKIE) ? "/console" : "/login";
    url.pathname = `/${locale}${pathname === "/" ? landing : pathname}`;
    return NextResponse.redirect(url);
  }

  const segments = pathname.split("/").filter(Boolean);
  const locale = segments[0] === "ar" ? "ar" : DEFAULT_LOCALE;
  const section = segments[1] ?? "";

  if (!GUARDED.includes(section)) return NextResponse.next();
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
