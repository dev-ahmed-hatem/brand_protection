"use server";

/* The sign-in path, as server actions.
 *
 * Everything here exists because of one awkward fact: the session lives in a
 * cookie that Django sets, and a server component cannot set cookies. So each
 * step that mints, rotates or clears a session is a server action — a plain
 * `<form action={...}>` with no client JavaScript, which is also why the
 * whole flow still works with scripting off.
 *
 * Two details matter:
 *
 *   · `Set-Cookie` from Django is copied into this response rather than
 *     proxied. Django rotates the session key on sign-in and on MFA
 *     verification (session fixation), and it sets the CSRF cookie alongside
 *     it, so there is more than one cookie to carry and each has its own
 *     attributes. They are parsed and re-set rather than concatenated.
 *
 *   · Failures come back as a redirect carrying `?error=`, not as thrown
 *     state. That is the same pattern the tables and the password-reset
 *     screen already use: the resulting view is linkable, survives a reload
 *     and needs no client state.
 *
 * Nothing here trusts the redirect target from the response body blindly —
 * `next` is matched against a known set of destinations, because a `next`
 * taken as given is an open redirect waiting to happen.
 */

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { BACKEND_URL, CSRF_COOKIE, CSRF_HEADER, type ApiErrorBody } from "./api";

/** Where the backend is allowed to send a browser after a step. */
const NEXT_PATHS = new Set(["/console", "/portal", "/login/mfa", "/login/mfa/enroll"]);

/** The cookie holding recovery codes between enrolment and the one screen
 *  that shows them. Server-set, httpOnly, and dropped as soon as the user
 *  acknowledges them. */
const RECOVERY_COOKIE = "bp_recovery_once";

interface AuthResult<T> {
  ok: boolean;
  data: T | null;
  error: Partial<ApiErrorBody> | null;
}

/** Parse one `Set-Cookie` line into something `cookies().set()` accepts. */
function parseCookie(line: string): {
  name: string;
  value: string;
  options: Record<string, unknown>;
} | null {
  const [pair, ...attributes] = line.split(";");
  const eq = pair.indexOf("=");
  if (eq < 1) return null;

  const options: Record<string, unknown> = {};
  for (const attribute of attributes) {
    const split = attribute.indexOf("=");
    const key = (split === -1 ? attribute : attribute.slice(0, split)).trim().toLowerCase();
    const value = split === -1 ? "" : attribute.slice(split + 1).trim();
    switch (key) {
      case "path":
        options.path = value;
        break;
      case "domain":
        options.domain = value;
        break;
      case "max-age":
        options.maxAge = Number(value);
        break;
      case "expires":
        options.expires = new Date(value);
        break;
      case "samesite":
        options.sameSite = value.toLowerCase();
        break;
      case "secure":
        options.secure = true;
        break;
      case "httponly":
        options.httpOnly = true;
        break;
      default:
        break;
    }
  }

  return {
    name: pair.slice(0, eq).trim(),
    value: decodeURIComponent(pair.slice(eq + 1).trim()),
    options,
  };
}

/**
 * Call an auth endpoint and carry its cookies into this response.
 *
 * `duringRender` is for the one caller that is not an action. Next refuses
 * a cookie write outside a Server Action or Route Handler, and it is right
 * to: a render may be replayed, streamed or discarded, so a Set-Cookie
 * raised there has no reliable response to travel on. The enrolment screen
 * nevertheless has to POST while rendering, because the secret it displays
 * is what the POST returns. That call sets no cookie it needs — the pending
 * sign-in cookie already exists and the backend resumes rather than
 * reissues — so the write is skipped rather than attempted and thrown.
 *
 * Skipped explicitly at the call site, not swallowed globally: every other
 * caller here mints or clears a session, and one of those failing silently
 * is a user who appears signed in and is not.
 */
async function callAuth<T>(
  path: string,
  body?: unknown,
  method = "POST",
  duringRender = false,
): Promise<AuthResult<T>> {
  const store = await cookies();

  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const existing = store
    .getAll()
    .map((c) => `${c.name}=${c.value}`)
    .join("; ");
  if (existing) headers.Cookie = existing;

  /* Django enforces CSRF on its session auth deliberately, and these
   * endpoints are unsafe methods. The token is whatever the browser already
   * holds; on a first visit there is none, and Django accepts that because
   * there is no session to protect yet. */
  const csrf = store.get(CSRF_COOKIE)?.value;
  if (csrf) headers[CSRF_HEADER] = csrf;

  let response: Response;
  try {
    response = await fetch(`${BACKEND_URL}/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      redirect: "manual",
    });
  } catch (error) {
    return {
      ok: false,
      data: null,
      error: {
        code: "backend_unreachable",
        message:
          "The API is not responding. If you are running this locally, " +
          "start the backend with `python manage.py runserver`.",
        messageAr: "لا تتوفر الخدمة. تأكد من تشغيل الخادم الخلفي.",
        detail: { cause: String(error) },
      },
    };
  }

  for (const line of response.headers.getSetCookie()) {
    if (duringRender) break;
    const parsed = parseCookie(line);
    if (!parsed) continue;
    /* A deletion arrives as an empty value with an expiry in the past, and
     * setting that verbatim leaves a dead cookie the browser still sends. */
    if (parsed.value === "" && (parsed.options.maxAge === 0 || parsed.options.expires)) {
      store.delete(parsed.name);
      continue;
    }
    store.set(parsed.name, parsed.value, parsed.options);
  }

  const text = await response.text();
  const parsed = text ? JSON.parse(text) : null;

  if (!response.ok) {
    return { ok: false, data: null, error: (parsed ?? {}) as Partial<ApiErrorBody> };
  }
  return { ok: true, data: parsed as T, error: null };
}

/** Where to send the browser next, refusing anything not on the list. */
function safeNext(locale: string, next: unknown, fallback = "/console"): string {
  const path = typeof next === "string" && NEXT_PATHS.has(next) ? next : fallback;
  return `/${locale}${path}`;
}

/**
 * The page the visitor was trying to reach before being redirected here.
 *
 * Only honoured once the sign-in has actually completed, and only for a
 * path on this origin under the console or the portal. A `from` taken as
 * given is an open redirect, and one that survives a *failed* sign-in is a
 * way to steer somebody's next attempt somewhere else entirely.
 */
function safeFrom(locale: string, from: unknown): string | null {
  if (typeof from !== "string" || !from.startsWith("/")) return null;
  // `//evil.example` and `/\evil.example` are both read as a host by
  // browsers, so a leading slash alone is not enough of a check.
  if (from.startsWith("//") || from.startsWith("/\\")) return null;
  const allowed = [`/${locale}/console`, `/${locale}/portal`];
  return allowed.some((prefix) => from === prefix || from.startsWith(`${prefix}/`) || from.startsWith(`${prefix}?`))
    ? from
    : null;
}

/** Carry the failure to the screen that will show it. */
function failure(to: string, error: Partial<ApiErrorBody> | null, extra = ""): string {
  const code = error?.code ?? "error";
  const message = error?.message ?? "";
  const messageAr = error?.messageAr ?? "";
  const query = new URLSearchParams({ error: code, m: message, mAr: messageAr });
  return `${to}?${query.toString()}${extra}`;
}

function localeOf(form: FormData): string {
  const locale = String(form.get("locale") ?? "en");
  return locale === "ar" ? "ar" : "en";
}

/* ── Sign-in ───────────────────────────────────────────────────────────── */

export async function signInAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const email = String(form.get("email") ?? "").trim();
  const password = String(form.get("password") ?? "");
  const from = safeFrom(locale, form.get("from"));

  if (!email || !password) {
    redirect(
      failure(`/${locale}/login`, {
        code: "missing_credentials",
        message: "Enter your email address and password.",
        messageAr: "أدخل البريد الإلكتروني وكلمة المرور.",
      }),
    );
  }

  const result = await callAuth<{ status: string; next: string; methods: string[] }>(
    "/auth/sign-in",
    { email, password },
  );

  if (!result.ok || !result.data) {
    redirect(
      failure(
        `/${locale}/login`,
        result.error,
        `&email=${encodeURIComponent(email)}`,
      ),
    );
  }

  /* Back to what they asked for, but only once they are actually signed
     in — and never instead of the second factor. */
  const next = safeNext(locale, result.data.next);
  redirect(result.data.status === "authenticated" && from ? from : next);
}

/* ── Second factor ─────────────────────────────────────────────────────── */

export async function verifyMfaAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  /* Authenticator apps and password managers insert spaces into the six
   * digits; refusing a correct code over its formatting is pure friction. */
  const code = String(form.get("code") ?? "").replace(/\s+/g, "");

  const result = await callAuth<{ next: string }>("/auth/mfa/verify", { code });

  if (!result.ok || !result.data) {
    redirect(failure(`/${locale}/login/mfa`, result.error));
  }

  redirect(safeNext(locale, result.data.next));
}

/* ── First enrolment ───────────────────────────────────────────────────── */

/** Begin — or resume — TOTP enrolment for the pending sign-in.
 *
 * Called while rendering the enrolment screen, which has to show the secret.
 * The backend resumes an enrolment already in progress rather than minting a
 * new secret, so a reload does not invalidate the code just scanned. */
export async function beginEnrolment(): Promise<
  { deviceId: string; secret: string; uri: string } | null
> {
  const result = await callAuth<{ deviceId: string; secret: string; uri: string }>(
    "/auth/mfa/enrol/start",
    undefined,
    "POST",
    /* During render: see `callAuth`. Without this the screen throws
       "Cookies can only be modified in a Server Action or Route Handler"
       before it can show anything. */
    true,
  );
  return result.ok ? result.data : null;
}

export async function confirmEnrolmentAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const deviceId = String(form.get("deviceId") ?? "");
  const code = String(form.get("code") ?? "").replace(/\s+/g, "");

  const result = await callAuth<{ recoveryCodes: string[]; next: string }>(
    "/auth/mfa/enrol/confirm",
    { deviceId, code },
  );

  if (!result.ok || !result.data) {
    redirect(failure(`/${locale}/login/mfa/enroll`, result.error));
  }

  /* Recovery codes are returned exactly once and stored only as keyed
   * hashes. They are handed to the next screen in an httpOnly cookie rather
   * than in the URL: a query string lands in browser history, in a referrer
   * and in any proxy log on the way. */
  const store = await cookies();
  store.set(
    RECOVERY_COOKIE,
    /* The landing path travels with them: enrolment completes the sign-in,
       and a tenant user belongs in the portal rather than the console. */
    JSON.stringify({ codes: result.data.recoveryCodes, next: result.data.next }),
    {
      httpOnly: true,
      sameSite: "strict",
      path: "/",
      maxAge: 60 * 15,
    },
  );

  redirect(`/${locale}/login/mfa/recovery`);
}

/** The codes, for the one screen that shows them. */
export async function recoveryCodesOnce(): Promise<string[]> {
  const raw = (await cookies()).get(RECOVERY_COOKIE)?.value;
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw) as { codes?: unknown };
    return Array.isArray(parsed.codes) ? parsed.codes.map(String) : [];
  } catch {
    return [];
  }
}

/** "I have saved them." Drops the cookie and goes on into the product. */
export async function acknowledgeRecoveryCodesAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const store = await cookies();

  /* `safeNext` refuses anything but a known destination, so a tampered
     cookie lands on the console rather than anywhere it likes. */
  let next = `/${locale}/console`;
  try {
    const parsed = JSON.parse(store.get(RECOVERY_COOKIE)?.value ?? "{}") as { next?: unknown };
    next = safeNext(locale, parsed.next);
  } catch {
    // Keep the default.
  }

  store.delete(RECOVERY_COOKIE);
  redirect(next);
}

/* ── Sign-out ──────────────────────────────────────────────────────────── */

export async function signOutAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  await callAuth("/auth/sign-out");
  /* Whatever the backend said, the local session cookie goes. A sign-out
   * that leaves the browser holding a cookie is not a sign-out. */
  const store = await cookies();
  store.delete("bp_session");
  redirect(`/${locale}/login`);
}

/* ── Password reset ────────────────────────────────────────────────────── */

export async function forgotPasswordAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const email = String(form.get("email") ?? "").trim();

  /* The answer is the same either way — see the note on the screen. A failure
   * here is not reported differently for the same reason. */
  await callAuth("/auth/forgot-password", { email });
  redirect(`/${locale}/forgot-password?sent`);
}

export async function resetPasswordAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const token = String(form.get("token") ?? "");
  const password = String(form.get("password") ?? "");
  const confirm = String(form.get("confirm") ?? "");

  if (password !== confirm) {
    redirect(
      failure(
        `/${locale}/reset-password`,
        {
          code: "password_mismatch",
          message: "The two passwords do not match.",
          messageAr: "كلمتا المرور غير متطابقتين.",
        },
        `&token=${encodeURIComponent(token)}`,
      ),
    );
  }

  const result = await callAuth("/auth/reset-password", { token, password });

  if (!result.ok) {
    redirect(
      failure(`/${locale}/reset-password`, result.error, `&token=${encodeURIComponent(token)}`),
    );
  }

  redirect(`/${locale}/login?reset=1`);
}

/* ── Accepting an invitation ───────────────────────────────────────────── */

/**
 * Set a password against an invitation token, which also signs you in.
 *
 * The same shape as the reset path, and for the same reason: the token in
 * the link is the credential, so this is one of the few actions that runs
 * unauthenticated and mints a session. It lives in `auth.ts` rather than
 * with the other account actions because of that — everything in
 * `accountActions.ts` assumes a session already exists.
 *
 * The routing afterwards is the server's. An operator account is compelled
 * to hold a second factor (NFR-SEC-04), so accepting an operator invitation
 * lands on the enrolment step rather than on a session; a portal user lands
 * on the portal. Deciding that here would be a second copy of a rule the
 * sign-in path already owns.
 */
export async function acceptInvitationAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const token = String(form.get("token") ?? "");
  const password = String(form.get("password") ?? "");
  const confirm = String(form.get("confirm") ?? "");
  const carry = `&token=${encodeURIComponent(token)}`;

  if (password !== confirm) {
    redirect(
      failure(
        `/${locale}/accept-invite`,
        {
          code: "password_mismatch",
          message: "The two passwords do not match.",
          messageAr: "كلمتا المرور غير متطابقتين.",
        },
        carry,
      ),
    );
  }

  const result = await callAuth<{ status: string; next: string }>(
    "/auth/accept-invitation",
    { token, password },
  );

  if (!result.ok || !result.data) {
    redirect(failure(`/${locale}/accept-invite`, result.error, carry));
  }

  redirect(safeNext(locale, result.data.next));
}

/* ── Self-service registration (FR-TEN-07) ─────────────────────────────── */

/**
 * Register. Always lands on the "check your email" screen.
 *
 * The destination does not depend on the outcome, and that is the whole
 * design: the endpoint answers identically whether the address is new,
 * already has an account, or is past a throttle, because a sign-up form that
 * replies "that address is taken" enumerates the client list. A screen that
 * said "sent" only on success would reintroduce the oracle the endpoint was
 * careful to avoid.
 *
 * What *is* reported is the password policy and a missing field. Those are
 * facts about the form just submitted rather than about who else exists, so
 * they come back as a refusal with the field named — and the typed values are
 * carried so nobody retypes their company name because of a short password.
 */
export async function registerAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const field = (name: string) => String(form.get(name) ?? "").trim();

  const email = field("email");
  const password = String(form.get("password") ?? "");
  const confirm = String(form.get("confirm") ?? "");

  /* Everything except the passwords, so a refusal reopens a filled-in form.
     The password is deliberately not carried: a credential in a query string
     is a credential in a browser history. */
  const typed = new URLSearchParams({
    email,
    name: field("name"),
    organisation: field("organisation"),
    organisationAr: field("organisationAr"),
    sector: field("sector"),
    primaryDomain: field("primaryDomain"),
  });

  if (password !== confirm) {
    redirect(
      failure(
        `/${locale}/register`,
        {
          code: "password_mismatch",
          message: "The two passwords do not match.",
          messageAr: "كلمتا المرور غير متطابقتين.",
        },
        `&${typed.toString()}`,
      ),
    );
  }

  const result = await callAuth("/auth/register", {
    email,
    name: field("name"),
    password,
    organisation: field("organisation"),
    organisationAr: field("organisationAr"),
    sector: field("sector"),
    primaryDomain: field("primaryDomain"),
    locale,
  });

  if (!result.ok) {
    redirect(failure(`/${locale}/register`, result.error, `&${typed.toString()}`));
  }

  redirect(`/${locale}/verify-email?sent=${encodeURIComponent(email)}`);
}

/**
 * Follow a verification link, which provisions the tenant and signs them in.
 *
 * Signing in here rather than returning to the sign-in screen is the server's
 * doing and this action only follows its `next` — the same arrangement as
 * accepting an invitation, so the MFA policy is applied in one place rather
 * than predicted in two.
 */
export async function verifyEmailAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const token = String(form.get("token") ?? "");

  const result = await callAuth<{ status: string; next: string }>(
    "/auth/verify-email",
    { token },
  );

  if (!result.ok || !result.data) {
    redirect(
      failure(
        `/${locale}/verify-email`,
        result.error,
        `&token=${encodeURIComponent(token)}`,
      ),
    );
  }

  /* A freshly verified client has a tenant, an account and possibly a domain
     already being watched — and nothing else. The onboarding checklist is
     where they finish, so it is the destination rather than the dashboard.
     `safeNext` still decides whether they belong in the portal at all. */
  const next = safeNext(locale, result.data.next, "/portal");
  redirect(next.endsWith("/portal") ? `${next}/onboarding` : next);
}

/** Ask for another verification email. Same uninformative answer as above. */
export async function resendVerificationAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const email = String(form.get("email") ?? "").trim();

  await callAuth("/auth/resend-verification", { email });
  redirect(`/${locale}/verify-email?sent=${encodeURIComponent(email)}&again=1`);
}
