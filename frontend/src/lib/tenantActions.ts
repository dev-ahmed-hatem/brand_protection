"use server";

/* Onboarding and running a client, as server actions.
 *
 * FR-TEN-01 asks that a client can be taken on end to end with no developer
 * involvement, and this is the half of that claim the frontend owes: the
 * onboarding form, the configuration a signed contract changes, the quota a
 * sales conversation moves, the authorisation that makes takedowns lawful,
 * and the lifecycle a client eventually leaves by.
 *
 * Three of these are not ordinary settings and are treated accordingly:
 *
 *   · `setTimeoutPolicyAction` is routed through the tenant patch but is
 *     the one setting that decides whether the platform may act against a
 *     live site without a person (FR-ESC-07). The screen states that; the
 *     server audits the previous and new value by name.
 *   · `overrideQuotaAction` requires a reason, because a limit that differs
 *     from the package is a commercial decision somebody has to be able to
 *     account for later (FR-QTA-02/03).
 *   · `destroyKeysAction` is irreversible and reads nothing back. It is the
 *     crypto-shred (FR-FDB-08) and the screen asks for the tenant's own
 *     short name to be typed before it is offered.
 *
 * None of these decides anything. `tenant.manage`, `quota.override`,
 * `platform.configure` and `tenant_key.destroy` are checked on the call,
 * and the lifecycle machine in `apps/tenancy/services.py` refuses an
 * illegal move whatever the screen drew (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { patch, post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where a tenancy action may return the viewer to. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/admin`, `/${locale}/console/settings`],
    `/${locale}/console/admin`,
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
const flag = (form: FormData, field: string) => form.get(field) === "1";

/** A number the form may legitimately have left empty, so the server's own
 *  default applies rather than a NaN the user never typed. */
function count(form: FormData, field: string): number | null {
  const value = Number(text(form, field));
  return Number.isFinite(value) && value > 0 ? Math.trunc(value) : null;
}

/* ── Taking a client on ────────────────────────────────────────────────── */

/**
 * Create a tenant (FR-TEN-01).
 *
 * Every field the form collects travels; the endpoint fills the rest from
 * the package tier. It also bootstraps the rows a tenant cannot function
 * without — distribution lists, so the first report generation does not
 * fail for a reason nobody configured.
 *
 * On success this goes to the new tenant's own screen rather than back to
 * the list: onboarding continues there with quotas, brand authorisation and
 * the first users, and a list is not where any of that happens.
 */
export async function createTenantAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);

  let created: { id: string };
  try {
    created = await post<{ id: string }>("/tenants", {
      name: text(form, "name"),
      nameAr: text(form, "nameAr"),
      shortName: text(form, "shortName"),
      sector: text(form, "sector"),
      sectorAr: text(form, "sectorAr"),
      packageTier: text(form, "packageTier") || "pro",
      mark: text(form, "mark"),
      accent: text(form, "accent") || "#3f6cb4",
      defaultCadence: text(form, "defaultCadence") || "daily",
      fourEyesRequired: flag(form, "fourEyesRequired"),
      holdMinutes: count(form, "holdMinutes") ?? 30,
      timeoutPolicy: text(form, "timeoutPolicy") || "hold_indefinitely",
      locale: text(form, "tenantLocale") || "en",
      timezone: text(form, "timezone") || "Asia/Riyadh",
      retentionYears: count(form, "retentionYears") ?? 7,
    });
  } catch (error) {
    redirect(failure(`/${locale}/console/admin/new`, error));
  }

  redirect(`/${locale}/console/admin/${encodeURIComponent(created.id)}?created=1`);
  /* `back` is read above so an invalid `return` is still rejected rather
     than ignored; the destination here is fixed. */
  void back;
}

/* ── Running one ───────────────────────────────────────────────────────── */

/**
 * Change a tenant's configuration.
 *
 * Only the fields a form actually sent are included, because `PATCH
 * /tenants/{id}` audits each field that moved — sending the whole record
 * every time would record a change to everything on screen whenever
 * anything on screen changed, and an audit trail that says that is no use
 * to the person reading it later.
 */
export async function patchTenantAction(form: FormData): Promise<void> {
  const body: Record<string, unknown> = {};
  const put = (key: string, value: unknown) => {
    if (value !== null && value !== "") body[key] = value;
  };

  put("name", text(form, "name"));
  put("nameAr", text(form, "nameAr"));
  put("sector", text(form, "sector"));
  put("sectorAr", text(form, "sectorAr"));
  put("accent", text(form, "accent"));
  put("defaultCadence", text(form, "defaultCadence"));
  put("locale", text(form, "tenantLocale"));
  put("timezone", text(form, "timezone"));
  put("retentionYears", count(form, "retentionYears"));
  put("holdMinutes", count(form, "holdMinutes"));
  put("timeoutPolicy", text(form, "timeoutPolicy"));

  /* Booleans are sent only when the form said it was editing them, since
     an absent checkbox and an unticked one are the same thing in a POST
     and "false" is a real value here. */
  if (form.get("editsFourEyes") === "1") body.fourEyesRequired = flag(form, "fourEyesRequired");

  await act(
    form,
    () => patch(`/tenants/${id(form, "tenantId")}`, body),
    `&act=${text(form, "panel") || "config"}&id=${id(form, "tenantId")}`,
  );
}

/**
 * Move a tenant through its lifecycle (FR-TEN-05).
 *
 * The screen offers only what `lifecycleOptions` said was legal, so this
 * normally succeeds; the refusals are the interesting part, and they name
 * what is permitted instead. Closing is final — a closed tenant may have
 * been crypto-shredded, so there is nothing to reopen into.
 */
export async function setLifecycleAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/tenants/${id(form, "tenantId")}/lifecycle`, {
        lifecycle: text(form, "lifecycle"),
      }),
    `&act=lifecycle&id=${id(form, "tenantId")}`,
  );
}

/**
 * Override one quota limit, with a reason (FR-QTA-02/03).
 *
 * The reason is mandatory on the server and the history is shown on the
 * screen beneath the limit, so the next person to look at a number that
 * does not match the package can read why in the place they noticed it.
 */
export async function overrideQuotaAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/tenants/${id(form, "tenantId")}/quotas`, {
        limitName: text(form, "limitName"),
        newValue: text(form, "newValue"),
        reason: text(form, "reason"),
        reasonAr: text(form, "reasonAr"),
      }),
    `&act=quota&id=${id(form, "limitName")}`,
  );
}

/**
 * Record the brand authorisation that makes takedowns lawful (FR-TEN-06).
 *
 * Without one on file, submission is blocked for the tenant — asserting
 * somebody else's trade mark to a registrar on no authority is the thing
 * this field exists to prevent. The document hash travels so the record
 * names a specific document rather than the fact that one was once seen.
 */
export async function recordBrandAuthorisationAction(form: FormData): Promise<void> {
  const expires = text(form, "expiresAt");
  await act(
    form,
    () =>
      post(`/tenants/${id(form, "tenantId")}/brand-authorisation`, {
        authorisingParty: text(form, "authorisingParty"),
        authorisingPartyAr: text(form, "authorisingPartyAr"),
        documentName: text(form, "documentName"),
        documentSha256: text(form, "documentSha256"),
        effectiveFrom: text(form, "effectiveFrom"),
        expiresAt: expires || null,
      }),
    `&act=brand&id=${id(form, "tenantId")}`,
  );
}

/* ── Keys ──────────────────────────────────────────────────────────────── */

/** Rotate a tenant's data encryption key. Re-wraps, and reads nothing back
 *  differently: existing evidence stays readable. */
export async function rotateKeyAction(form: FormData): Promise<void> {
  await act(form, () => post(`/tenants/${id(form, "tenantId")}/keys/rotate`));
}

/**
 * Crypto-shred a tenant (FR-FDB-08). Irreversible.
 *
 * Every piece of that tenant's evidence and every encrypted field becomes
 * permanently unreadable. The server requires a reason and refuses while
 * the tenant is still active; this layer adds one more gate, which is that
 * the operator has to type the tenant's own short name. A confirmation
 * somebody can click through without reading is not a confirmation, and
 * this is the one action on the platform with nothing behind it.
 */
export async function destroyKeysAction(form: FormData): Promise<void> {
  const typed = text(form, "confirm");
  const expected = text(form, "shortName");
  const panel = `&act=destroy&id=${id(form, "tenantId")}`;

  if (!expected || typed !== expected) {
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        `Type ${expected || "the tenant's short name"} exactly to confirm.`,
        `اكتب ${expected || "الاسم المختصر للعميل"} بالضبط للتأكيد.`,
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post(`/tenants/${id(form, "tenantId")}/keys/destroy`, undefined, {
        reason: text(form, "reason"),
      }),
    panel,
  );
}
