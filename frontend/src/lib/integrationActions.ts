"use server";

/* The machine surface, as server actions: API keys, webhooks, SIEM targets.
 *
 * Everything here hands out or withdraws a way for something that is not a
 * person to reach this platform, which makes two rules govern the file.
 *
 * **A secret is shown once and never travels in a URL.** Issuing a key or an
 * endpoint returns a credential the server cannot produce again — it keeps a
 * keyed hash and a display prefix, deliberately, so the database alone does
 * not yield a working credential. That secret reaches the screen through a
 * short-lived httpOnly cookie, exactly as recovery codes do in
 * `security.ts`, and for exactly the same reason: a query string is written
 * to browser history, to the referrer of the next request, and to every
 * proxy log in between. An invitation link may travel that way because it is
 * single-use and expires; a standing credential may not.
 *
 * **Withdrawing one breaks whatever is using it, immediately.** Revoking a
 * key is not a soft delete and there is no undo — the next request from that
 * integration is refused. So it is a panel naming the key and saying so,
 * rather than a button in a row that a mis-aimed click can press.
 *
 * `integration.manage` is super_admin and operator_admin. Checked on every
 * call by the service, not by the screen (FR-RBAC-02).
 *
 * One thing worth knowing before reading the retry action: the endpoint
 * behind it is a sweep, not a per-endpoint replay. See the note there.
 */

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { del, patch, post, put } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** An issued credential between minting it and the one screen that shows it.
 *
 *  Server-set, httpOnly, short-lived, and dropped the moment it is
 *  acknowledged. The same cookie serves API keys and webhook secrets because
 *  it is the same act — here is a credential, this is your only sight of it —
 *  and `kind` is what the screen reads to label it correctly. */
const ISSUED_COOKIE = "bp_issued_credential";

export interface IssuedCredential {
  kind: "apiKey" | "webhook";
  /** What it belongs to, so the panel can name it without a second read. */
  label: string;
  secret: string;
  /** Webhooks only: the headers a receiver verifies a delivery with. There
   *  is no point handing somebody a signing secret and leaving them to
   *  discover which header it signs. */
  signatureHeader?: string;
  timestampHeader?: string;
}

async function stash(issued: IssuedCredential): Promise<void> {
  (await cookies()).set(ISSUED_COOKIE, JSON.stringify(issued), {
    httpOnly: true,
    sameSite: "strict",
    path: "/",
    maxAge: 60 * 15,
  });
}

/** The credential, for the one screen that shows it. Null once acknowledged
 *  or once the fifteen minutes are up, which is the truth of the situation:
 *  the server kept a hash and cannot produce it again. */
export async function issuedCredentialOnce(): Promise<IssuedCredential | null> {
  const raw = (await cookies()).get(ISSUED_COOKIE)?.value;
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as IssuedCredential;
    return parsed && typeof parsed.secret === "string" ? parsed : null;
  } catch {
    return null;
  }
}

export async function acknowledgeCredentialAction(form: FormData): Promise<void> {
  const back = returnTo(localeOf(form), form);
  (await cookies()).delete(ISSUED_COOKIE);
  redirect(back);
}

/** Where an integration action may return the viewer to.
 *
 *  The two integration screens, plus the tenant admin screen — a SIEM target
 *  is per-tenant configuration and lives where the rest of a client's
 *  configuration lives, not on the cross-tenant registry. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/console/integrations`,
      `/${locale}/console/admin`,
      `/${locale}/console/settings`,
    ],
    `/${locale}/console/integrations`,
  );
}

async function act(
  form: FormData,
  call: () => Promise<unknown>,
  panel = "",
): Promise<never> {
  const back = returnTo(localeOf(form), form);
  try {
    await call();
  } catch (error) {
    redirect(failure(back, error, panel));
  }
  redirect(back);
}

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();
const id = (form: FormData, field: string) => encodeURIComponent(text(form, field));
const list = (form: FormData, field: string) =>
  form.getAll(field).map((v) => String(v).trim()).filter(Boolean);

/* ── API keys (FR-API-03, FR-API-04) ──────────────────────────────────── */

/**
 * Mint a key for one tenant, and show the secret once.
 *
 * The scopes are checkboxes rather than a free-text field because the server
 * refuses an unknown one by name, and a list the operator has to remember is
 * a list they will get wrong. They are still sent as given and still
 * validated server-side — the checkboxes decide what is easy to ask for, not
 * what is allowed.
 *
 * Expiry and rate limit are optional and omitted when blank, so the server's
 * own defaults apply rather than a zero this layer invented.
 *
 * The date field gives a day; the column is a timestamp. It is sent as the
 * last second of that day in UTC, and the panel says so. Sent as a bare
 * date it would become midnight at the *start* of it, and a key chosen to
 * last until the 31st would stop working on the 30th — the kind of
 * off-by-one that is found at two in the morning by whatever stopped
 * calling.
 */
export async function createApiKeyAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = "&act=new-key";

  const scopes = list(form, "scopes");
  if (!scopes.length) {
    redirect(
      refuse(
        back,
        "Choose at least one scope. A key that may do nothing is not a key.",
        "اختر نطاقاً واحداً على الأقل. المفتاح الذي لا يخوّل شيئاً ليس مفتاحاً.",
        panel,
      ),
    );
  }

  const expiresAt = text(form, "expiresAt");
  const rateLimit = text(form, "rateLimitPerMin");

  let issued: { secret?: string; label?: string };
  try {
    issued = await post<{ secret?: string; label?: string }>(
      "/integrations/keys",
      {
        label: text(form, "label"),
        scopes,
        ...(expiresAt ? { expiresAt: `${expiresAt}T23:59:59Z` } : {}),
        ...(rateLimit ? { rateLimitPerMin: Number(rateLimit) } : {}),
      },
      { tenant: text(form, "tenantId") },
    );
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  if (issued.secret) {
    await stash({
      kind: "apiKey",
      label: issued.label ?? text(form, "label"),
      secret: issued.secret,
    });
  }

  redirect(`${back}${back.includes("?") ? "&" : "?"}act=issued`);
}

/**
 * Revoke a key.
 *
 * Immediate and not reversible: the next request carrying it is refused, and
 * a new key is a new secret rather than this one reinstated. The row stays
 * on the screen afterwards, greyed — a key that vanishes takes its audit
 * trail with it, and "which key was that integration using in June" is a
 * question asked after an incident, not before.
 */
export async function revokeApiKeyAction(form: FormData): Promise<void> {
  await act(
    form,
    () => del(`/integrations/keys/${id(form, "keyId")}`),
    `&act=revoke-key&id=${id(form, "keyId")}`,
  );
}

/* ── Webhooks (FR-API-05) ─────────────────────────────────────────────── */

/**
 * Register an endpoint, and show its signing secret once.
 *
 * HTTPS is refused server-side with its reason — the payload carries case
 * identifiers and findings — so this does not re-check it. The refusal is
 * more specific than anything this layer would say, and a second copy of the
 * rule is a second thing to keep in step.
 *
 * The panel afterwards shows the secret together with the two headers a
 * receiver needs to verify a delivery. Handing somebody a signing secret and
 * leaving them to find out what it signs is how an integrator ends up
 * checking the digest and not the timestamp, which accepts a captured
 * payload for ever.
 */
export async function createWebhookAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = "&act=new-endpoint";

  const events = list(form, "events");
  if (!events.length) {
    redirect(
      refuse(
        back,
        "Choose at least one event. An endpoint subscribed to nothing is never called.",
        "اختر حدثاً واحداً على الأقل. نقطة الاستقبال غير المشتركة في أي حدث لن تُستدعى.",
        panel,
      ),
    );
  }

  let created: {
    secret?: string;
    url?: string;
    signatureHeader?: string;
    timestampHeader?: string;
  };
  try {
    created = await post("/integrations/webhooks", { url: text(form, "url"), events }, {
      tenant: text(form, "tenantId"),
    });
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  if (created.secret) {
    await stash({
      kind: "webhook",
      label: created.url ?? text(form, "url"),
      secret: created.secret,
      signatureHeader: created.signatureHeader,
      timestampHeader: created.timestampHeader,
    });
  }

  redirect(`${back}${back.includes("?") ? "&" : "?"}act=issued`);
}

/**
 * Pause an endpoint, or put it back.
 *
 * Resuming clears the consecutive-failure count server-side, which is what
 * makes it a repair rather than a toggle: an endpoint marked `failing` after
 * seven refusals has been fixed at the other end, and leaving the count
 * where it was would have it trip again on the first flake.
 */
export async function setWebhookStatusAction(form: FormData): Promise<void> {
  await act(form, () =>
    patch(`/integrations/webhooks/${id(form, "endpointId")}`, {
      status: text(form, "status"),
    }),
  );
}

/**
 * Re-attempt every delivery whose backoff has elapsed.
 *
 * A sweep, not a replay of one endpoint's queue: the endpoint takes no
 * endpoint id and retries what is due across all of them, capped at 200.
 * That is why the control sits over the delivery log rather than in an
 * endpoint's row — a button in a row that quietly acts on every tenant is
 * a button that will one day be pressed meaning something narrower.
 *
 * It is also why nothing is replayed that is not already due. A delivery
 * that exhausted its attempts stays exhausted; the backoff is the retry
 * policy, and this only declines to wait for the scheduler.
 */
export async function retryDeliveriesAction(form: FormData): Promise<void> {
  await act(form, () => post("/integrations/webhooks/retry"));
}

/* ── SIEM forwarding (FR-API-06) ──────────────────────────────────────── */

/**
 * Add a CEF target for one tenant.
 *
 * Per-tenant, so it lives on the screen where a client is configured rather
 * than on the cross-tenant registry — the same reasoning that kept the asset
 * controls off a second cross-tenant screen.
 *
 * UDP is offered and warned about rather than withheld. Plenty of SIEM
 * collectors only speak it, and refusing would mean the operator configures
 * it somewhere this product cannot see; what the screen must not do is let
 * it be chosen without saying that the events are then unencrypted and
 * undelivered-without-notice.
 */
export async function createCefTargetAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = "&act=cef";

  const port = Number(text(form, "port"));
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    redirect(
      refuse(
        back,
        "A port is a whole number between 1 and 65535.",
        "المنفذ رقم صحيح بين ١ و٦٥٥٣٥.",
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post(`/integrations/cef/${id(form, "tenantId")}`, {
        host: text(form, "host"),
        port,
        protocol: text(form, "protocol") || "tls",
        isActive: form.get("isActive") === "1",
      }),
    panel,
  );
}

/* ── Report distribution lists (FR-COM-08) ────────────────────────────── */

/**
 * Set who is copied on one tenant's reports of one type.
 *
 * `cc_list.manage` is super_admin and operator_admin only, which is why this
 * is the operator-side action and the client portal shows the same lists
 * read-only with "your account manager maintains these" — a client_admin's
 * Edit button would have been refused on every press.
 *
 * Addresses arrive as one textarea rather than a repeating field: these are
 * pasted from an email thread or a handover document, and a control that
 * demands one address at a time is a control people work around by putting
 * four in the first box. They are split on commas, semicolons and newlines
 * for the same reason.
 *
 * The shape check is deliberately crude — an `@` with something either side,
 * no spaces. Anything stricter rejects addresses that are legal and in use;
 * anything looser lets a trailing comma become a recipient, and the failure
 * then happens silently at send time, a month later, to a client who did not
 * get their report.
 */
export async function setCcListAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const reportType = text(form, "reportType");
  const panel = `&act=cc&id=${encodeURIComponent(`${text(form, "tenantId")}:${reportType}`)}`;

  const cc = addresses(form, "cc");
  const bcc = addresses(form, "bcc");
  const bad = [...cc, ...bcc].filter((a) => !/^[^\s@]+@[^\s@]+$/.test(a));
  if (bad.length) {
    redirect(
      refuse(
        back,
        `Not an email address: ${bad.join(", ")}`,
        `ليس بريداً إلكترونياً: ${bad.join("، ")}`,
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      put(`/notifications/cc-lists/${id(form, "tenantId")}`, {
        reportType,
        cc,
        bcc,
      }),
    panel,
  );
}

/** One textarea of addresses, split the way people actually paste them. */
function addresses(form: FormData, field: string): string[] {
  return String(form.get(field) ?? "")
    .split(/[,;\n]/)
    .map((value) => value.trim())
    .filter(Boolean);
}
