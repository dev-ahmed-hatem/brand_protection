"use server";

/* How each provider gets asked to take something down.
 *
 * A playbook is the address, the channel, the tone, the evidence and the
 * escalation window for one provider (FR-ADM-11). Three endpoints, and the
 * decisions they carry are of two kinds that need separating.
 *
 *   · **Creating and editing** a playbook changes what is sent, to whom, on
 *     our signature. It is a panel, and nearly every field on it is a
 *     sentence somebody has to be able to justify afterwards — which is why
 *     the server records the fields that moved and not merely that something
 *     did.
 *
 *   · **Retiring** one is a single press, because it is a decision complete
 *     in itself. A retired playbook is never selected for a new draft, and
 *     the row stays on the screen: a playbook that vanished would take its
 *     ninety days of observed outcomes with it, and "which registrar were we
 *     using in June" is a question asked after something went wrong.
 *
 *   · **Recomputing the outcomes** writes no new configuration at all. It
 *     re-reads the takedown rows and replaces six numbers per playbook — the
 *     numbers an operator decides a provider on.
 *
 * Three things shape what is here.
 *
 * **Every edit is partial, and that is a property of the endpoint rather
 * than of this file.** `PATCH /takedowns/playbooks/{id}` used to take the
 * same all-required schema as the create, which made it a full replace: an
 * edit that sent a destination also turned brand-seed back on, blanked all
 * four templates and un-retired a retired playbook. It now takes only the
 * fields named. So `patchPlaybookAction` can send the panel's fields and
 * `setPlaybookActiveAction` can send one boolean, and neither disturbs
 * anything it did not mention.
 *
 * **A blank field in the panel means blank, not absent.** That is the
 * opposite of the convention used for a quota or an API key expiry, where an
 * empty field is omitted so the server's default applies. There is no
 * default to fall back to here: clearing a policy citation or an escalation
 * path is a thing an operator means to do, and an action that dropped empty
 * values would make it impossible — the field would simply refuse to clear
 * and nothing would say why. The create path keeps the other convention,
 * because on a new record an empty field is "not stated" and the server's
 * default is what should apply.
 *
 * **Numbers travel as the strings they were typed as.** `Number("")` is 0
 * and `Number("x")` is NaN, which serialises to `null` — and the endpoint
 * drops a null. A typo would have looked like a save that did nothing.
 * Posted as a string it reaches the schema, which coerces an integer and
 * refuses anything else by name; the bound (1 to 90 days) is then the
 * service's refusal in its own words. Same reasoning as the scoring weight
 * and the permutation cap.
 *
 * `playbook.manage` is re-checked on all three calls, and the screen guards
 * itself on the same capability so an analyst gets a sentence rather than a
 * page of controls that would be refused (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { patch, post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where a playbook action may return the viewer to.
 *
 *  One screen. The query survives because it carries the screen's own
 *  filters, and `safeBack` strips this convention's keys — including the
 *  `created` and `recomputed` of a previous press, neither of which the next
 *  one may inherit. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/admin/playbooks`],
    `/${locale}/console/admin/playbooks`,
  );
}

const text = (form: FormData, field: string) => String(form.get(field) ?? "").trim();
const id = (form: FormData, field: string) => encodeURIComponent(text(form, field));
const list = (form: FormData, field: string) =>
  form.getAll(field).map((v) => String(v).trim()).filter(Boolean);

/** Append to a URL that may already carry the screen's own state. */
function withQuery(to: string, query: string): string {
  return `${to}${to.includes("?") ? "&" : "?"}${query}`;
}

/* ── The fields of a playbook, read off one form ───────────────────────── */

/**
 * The abuse types a playbook is selected for.
 *
 * Nothing ticked means *any*, which is what an empty `applies_to` means to
 * the selector — and the panel says so above the boxes, because the opposite
 * reading ("selected for nothing") is the natural one and would be a
 * playbook that is never chosen.
 *
 * The panel also sends `appliesToAll=1` when the operator chose "any"
 * explicitly, so an untouched edit of an any-type playbook posts an empty
 * list rather than the eleven types the read expanded it into. Saving that
 * expansion back is the quiet version of this mistake: the playbook keeps
 * working until the twelfth abuse type is added, and then stops selecting
 * for it with nothing on any screen having changed.
 */
function appliesTo(form: FormData): string[] {
  return form.get("appliesToAll") === "1" ? [] : list(form, "appliesTo");
}

/** The fields the panel posts, as the server names them.
 *
 *  `requiresBrandSeed` and `isActive` are read as checkboxes: absent means
 *  unticked, which is a real value here and not "unchanged". The panel always
 *  renders both, so an absent one is a malformed post rather than a choice —
 *  and on the edit path every field is present for the same reason, which is
 *  what makes a blank one mean blank. */
function body(form: FormData): Record<string, unknown> {
  return {
    provider: text(form, "provider"),
    providerAr: text(form, "providerAr"),
    kind: text(form, "kind"),
    channel: text(form, "channel"),
    destination: text(form, "destination"),
    appliesTo: appliesTo(form),
    language: text(form, "language"),
    escalateAfterDays: text(form, "escalateAfterDays"),
    expectedResponseDays: text(form, "expectedResponseDays"),
    escalationPath: text(form, "escalationPath"),
    escalationPathAr: text(form, "escalationPathAr"),
    policyCitation: text(form, "policyCitation"),
    subjectTemplate: text(form, "subjectTemplate"),
    bodyTemplate: text(form, "bodyTemplate"),
    subjectTemplateAr: text(form, "subjectTemplateAr"),
    bodyTemplateAr: text(form, "bodyTemplateAr"),
    requiresBrandSeed: form.get("requiresBrandSeed") === "1",
  };
}

/* ── Writes ───────────────────────────────────────────────────────────── */

/**
 * Add a provider (FR-ADM-11).
 *
 * The point of this screen being data rather than a deployment: an
 * operator_admin adds a registrar on a Tuesday and the next draft can
 * address it. So the refusals matter more than the happy path, and they are
 * the server's — an unknown channel, an email channel whose destination is
 * not an address, a template using a placeholder the renderer does not fill.
 *
 * Empty optional fields are dropped so the server's defaults apply on a new
 * record. The one field this layer will not invent is `kind`: a provider's
 * kind decides which escalation ladder applies, and a guess at it is a guess
 * at who to complain to next.
 */
export async function createPlaybookAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const panel = "&act=new";

  const fields = body(form);
  const payload = Object.fromEntries(
    Object.entries(fields).filter(([, value]) => value !== ""),
  );

  if (!text(form, "provider") || !text(form, "destination")) {
    redirect(
      refuse(
        back,
        "A playbook needs a provider and a destination before it can be saved.",
        "يجب تحديد المزوّد وجهة التقديم قبل الحفظ.",
        panel,
      ),
    );
  }

  let created: { id: string };
  try {
    created = await post<{ id: string }>("/takedowns/playbooks", payload);
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  /* Names the row that is new, because landing on a grid of eight cards
     where one of them was just added is the same as landing on a grid of
     eight cards. The screen marks that card and says so. */
  redirect(withQuery(back, `created=${encodeURIComponent(created.id)}`));
}

/**
 * Change one (FR-ADM-11).
 *
 * The whole panel is posted, and on this path an empty field is sent as
 * empty rather than dropped — see the note at the top of this file. The
 * endpoint changes only the fields it is given, so what is *not* on the panel
 * is what is left alone: the outcome figures, and `isActive`, which has its
 * own press.
 */
export async function patchPlaybookAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const playbookId = id(form, "playbookId");
  const panel = `&act=edit&id=${playbookId}`;

  if (!playbookId) {
    redirect(
      refuse(
        back,
        "No playbook was named for this edit.",
        "لم يُحدَّد دليل الإجراءات المطلوب تعديله.",
      ),
    );
  }

  try {
    await patch(`/takedowns/playbooks/${playbookId}`, body(form));
  } catch (error) {
    redirect(failure(back, error, panel));
  }

  redirect(back);
}

/**
 * Retire a playbook, or bring it back.
 *
 * Posts the state it wants rather than "flip this", so a double press is
 * idempotent and two tabs cannot race each other into opposite answers — the
 * same shape as the asset monitoring switch and the scoring rule.
 *
 * Retiring is not deleting and the screen keeps the row. A playbook carries
 * ninety days of observed outcomes and is referenced by every takedown ever
 * sent through it (`on_delete=PROTECT` on the takedown side says so), so
 * there is no version of this that removes it — only one that stops it being
 * selected for new drafts.
 */
export async function setPlaybookActiveAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);
  const playbookId = id(form, "playbookId");

  try {
    await patch(`/takedowns/playbooks/${playbookId}`, {
      isActive: form.get("isActive") === "1",
    });
  } catch (error) {
    redirect(failure(back, error, `&act=edit&id=${playbookId}`));
  }

  redirect(back);
}

interface RecomputeResponse {
  playbooks: number;
}

/**
 * Recompute the ninety-day outcome figures.
 *
 * Reads every tenant's takedown rows and replaces the submitted, removed,
 * rejected, no-response and median-hours figures on each playbook. Nothing
 * about a provider's configuration changes; what changes is the evidence the
 * configuration is judged by, which is why the press leaves an audit record
 * — between two recomputations those numbers also move incrementally as
 * takedowns resolve, so without one, "the removal rate dropped on Tuesday"
 * has two possible causes and no way to tell them apart.
 *
 * The outcome is a count with nowhere durable to live: the figures land on
 * the playbooks themselves and there is no run row. It travels in
 * `?recomputed=` and renders as a past-tense sentence about the press that
 * produced it, which `safeBack` then strips so the next press does not
 * inherit it. The same shape as `?recap=` on the operations screen.
 */
export async function recomputeOutcomesAction(form: FormData): Promise<void> {
  const locale = localeOf(form);
  const back = returnTo(locale, form);

  let result: RecomputeResponse;
  try {
    result = await post<RecomputeResponse>("/takedowns/playbooks/recompute", {});
  } catch (error) {
    redirect(failure(back, error));
  }

  redirect(withQuery(back, `recomputed=${result.playbooks}`));
}
