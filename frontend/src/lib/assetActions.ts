"use server";

/* What is monitored, what is never alerted on, and what has been silenced.
 *
 * Three lists that look alike on screen and answer different questions, so
 * the actions are grouped the way the data is rather than the way the page
 * is laid out:
 *
 *   · A **monitored asset** is something a client asked us to watch. Adding
 *     one spends a package quota (FR-QTA-04), and the refusal when the quota
 *     is full is the useful part — it names the limit rather than failing
 *     the form.
 *   · An **allowlist entry** says *this is ours*: it must never raise a
 *     finding at all (FR-AST-03). Permanent until removed.
 *   · A **suppression** says *we looked and it was nothing*: silence for a
 *     period, re-raised if the subject materially changes (FR-AST-04).
 *     Lifting one is undoing a judgement, so it carries a reason.
 *
 * Two of these need saying out loud because the screens are easy to misread:
 *
 *   · Deactivating an asset is not deleting it. Findings reference the asset
 *     that produced them, and a case whose origin has vanished cannot be
 *     explained to a client or an auditor. `DELETE /assets/{id}` deactivates
 *     — the verb is the HTTP one, not the outcome — which is why the control
 *     is a switch and not a bin.
 *   · Cadence is resolved server-side through four levels (FR-SCH-02), and
 *     the payload says which level won. Nothing here recomputes it: an asset
 *     override and a per-type override are written, and the effective value
 *     comes back from the server on the next read.
 *
 * `asset.configure` is checked on every call. A tenant user classifying a
 * discovered host of their own is the one asset write a client may make, and
 * it lives in `portalActions.ts` under its own narrower capability — see the
 * note there.
 */

import { redirect } from "next/navigation";
import { del, patch, post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where an asset action may return the viewer to.
 *
 *  Three screens reach these endpoints: a client's own admin screen, the
 *  operations screen where suppressions are listed across tenants, and the
 *  findings list where an analyst allowlists a known-good match. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [
      `/${locale}/console/admin`,
      `/${locale}/console/operations`,
      `/${locale}/console/findings`,
    ],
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

/* ── Monitored assets ──────────────────────────────────────────────────── */

/**
 * Add a monitored asset (FR-AST-02).
 *
 * The value is sent as typed. Normalisation — lowercasing, punycode, a
 * stripped `www.` or `@` — happens on the server and is what the duplicate
 * check runs against, so "Example.COM" cannot be added a second time as a
 * separate asset and billed twice against the domain quota. Doing it here as
 * well would mean two implementations of one rule, and the one the database
 * constraint agrees with is the server's.
 *
 * The quota refusal arrives as the backend's own wording, which names the
 * limit and the package. A form that said "could not add asset" would send
 * the operator off to ask why.
 */
export async function createAssetAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(
        "/assets",
        {
          label: text(form, "label"),
          labelAr: text(form, "labelAr"),
          assetType: text(form, "assetType"),
          value: text(form, "value"),
          cadenceOverride: text(form, "cadenceOverride"),
          severityFloor: text(form, "severityFloor"),
        },
        { tenant: text(form, "tenantId") },
      ),
    "&act=asset-new",
  );
}

/**
 * Rename an asset, or change its cadence override or severity floor.
 *
 * Names travel only when filled, because the endpoint audits each field that
 * moved (FR-AST-07) and sending the whole record every time would record a
 * change to everything on screen whenever anything on screen changed.
 *
 * The two overrides are different: blank is a real value there — it means
 * inherit — and clearing one is the point of the control, so they are always
 * sent rather than skipped for being empty.
 */
export async function patchAssetAction(form: FormData): Promise<void> {
  const body: Record<string, unknown> = {
    cadenceOverride: text(form, "cadenceOverride"),
    severityFloor: text(form, "severityFloor"),
  };
  const put = (key: string, value: string) => {
    if (value !== "") body[key] = value;
  };

  put("label", text(form, "label"));
  put("labelAr", text(form, "labelAr"));

  await act(
    form,
    () => patch(`/assets/${id(form, "assetId")}`, body),
    `&act=asset&id=${id(form, "assetId")}`,
  );
}

/**
 * Turn monitoring of one asset on or off.
 *
 * Posts the state it wants rather than "flip this", so a double press is
 * idempotent and two tabs cannot race each other into opposite answers.
 *
 * Off is a `PATCH` with `isActive: false` rather than the `DELETE` route,
 * even though that route also only deactivates: the two differ in the audit
 * action they record, and a switch an operator expects to be able to put
 * back belongs under the reversible one. `deactivateAssetAction` below is
 * the other verb, for a control that reads as retiring an asset.
 */
export async function setAssetActiveAction(form: FormData): Promise<void> {
  await act(
    form,
    () => patch(`/assets/${id(form, "assetId")}`, { isActive: flag(form, "active") }),
    `&act=asset&id=${id(form, "assetId")}`,
  );
}

/**
 * Stop monitoring an asset.
 *
 * Still not a delete, and the screen says so: the row stays, drawn inactive,
 * because the findings it produced reference it. There is nothing to confirm
 * beyond the press — the state is reversible with the same switch — so this
 * is a one-control form rather than a panel.
 */
export async function deactivateAssetAction(form: FormData): Promise<void> {
  await act(
    form,
    () => del(`/assets/${id(form, "assetId")}`),
    `&act=asset&id=${id(form, "assetId")}`,
  );
}

/**
 * Set the scan cadence for a whole asset type within one client (FR-SCH-02).
 *
 * The third of four resolution levels: an asset's own override wins, then
 * this, then the tenant default, then the package floor. The floor is a
 * floor and not a default — asking for hourly on a package whose minimum
 * interval is daily is refused in those words, which is why this does not
 * try to validate the pairing itself.
 */
export async function setTypeCadenceAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(
        "/assets/cadence",
        { assetType: text(form, "assetType"), cadence: text(form, "cadence") },
        { tenant: text(form, "tenantId") },
      ),
    `&act=cadence&id=${id(form, "assetType")}`,
  );
}

/* ── Allowlist (FR-AST-03) ─────────────────────────────────────────────── */

/**
 * Add a must-never-alert pattern.
 *
 * The note is refused empty here rather than on the server, which accepts
 * one. The reason is worth stating: an allowlist entry suppresses detection
 * permanently, and in a year the only thing distinguishing "our own campaign
 * microsite" from "somebody allowlisted a typo" is the sentence beside it.
 *
 * A regex is offered because the exact, suffix and CIDR forms cannot express
 * every real case, and it is the server that refuses one that does not
 * compile. This layer does not pre-check it: a pattern that satisfies a
 * JavaScript engine and fails Python's would be worse than no check at all.
 */
export async function addAllowlistAction(form: FormData): Promise<void> {
  const note = text(form, "note");
  if (!note) {
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        "Say what this pattern is, so the next person reading it knows why it never alerts.",
        "اكتب ما يمثله هذا النمط، ليعرف من يقرأه لاحقًا سبب استثنائه.",
        "&act=allowlist",
      ),
    );
  }

  await act(
    form,
    () =>
      post(
        "/assets/allowlist",
        {
          pattern: text(form, "pattern"),
          patternType: text(form, "patternType") || "exact",
          note,
          noteAr: text(form, "noteAr"),
        },
        { tenant: text(form, "tenantId") },
      ),
    "&act=allowlist",
  );
}

/**
 * Remove an allowlist entry.
 *
 * Deleted outright, unlike an asset: an entry is a rule rather than a record
 * of anything that happened, and its removal is audited with the pattern it
 * removed. The subject can raise findings again from the next scan, which is
 * the intended effect and why this is reached from a panel naming the
 * pattern rather than from a bare button in a row.
 */
export async function removeAllowlistAction(form: FormData): Promise<void> {
  await act(
    form,
    () => del(`/assets/allowlist/${id(form, "entryId")}`),
    `&act=allowlist-remove&id=${id(form, "entryId")}`,
  );
}

/* ── Suppressions (FR-AST-04) ──────────────────────────────────────────── */

/**
 * Lift a false-positive suppression early.
 *
 * This undoes somebody's judgement that a subject was nothing, so a reason
 * is required rather than leaning on the endpoint's `"manual"` default —
 * that default is there for the scheduled expiry job, which has no person to
 * ask. The subject can raise a finding again from the next scan.
 *
 * The reason travels as a query parameter because the endpoint takes it as
 * one. It is the only place in this module where a body would have been the
 * obvious choice and is not what the API offers.
 */
export async function liftSuppressionAction(form: FormData): Promise<void> {
  const reason = text(form, "reason");
  const panel = `&act=lift&id=${id(form, "suppressionId")}`;

  if (!reason) {
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        "Say why this is being un-suppressed. It will raise findings again.",
        "اذكر سبب إلغاء الكتم. سيعود هذا الموضوع إلى إنشاء النتائج.",
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post(`/assets/suppressions/${id(form, "suppressionId")}/lift`, undefined, {
        reason,
      }),
    panel,
  );
}

/* ── Discovered inventory (FR-EASM-03) ─────────────────────────────────── */

/**
 * Classify a discovered host, as an operator.
 *
 * Confirming is the moment the inventory feeds the allowlist (AC-M2-05), and
 * it happens on a human classification rather than on discovery, because a
 * certificate naming a subdomain is evidence that the subdomain exists and
 * not that it is ours.
 *
 * A client does this for themselves on the portal, through a different
 * endpoint under a narrower capability. This one is for an operator
 * classifying during onboarding, before the client has signed in at all.
 */
export async function classifyDiscoveredAction(form: FormData): Promise<void> {
  await act(
    form,
    () =>
      post(`/assets/discovered/${id(form, "discoveredId")}/classify`, {
        classification: text(form, "classification"),
      }),
    `&act=classify&id=${id(form, "discoveredId")}`,
  );
}
