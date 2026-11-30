"use server";

/* Issuing a report, sending it, and shaping the template it renders from.
 *
 * One rule shapes every control here: **an issued report is immutable, and a
 * correction is a new version.** Nothing in this module edits a report. The
 * three verbs are generate, publish, and publish-a-template-version, and all
 * three create something rather than changing something.
 *
 * What falls out of that, and is worth reading before adding to this file:
 *
 *   · **The report's name is its identity, not its label.** Generating with a
 *     name that already exists for that client produces v2 and supersedes
 *     v1 — which stays retrievable, unaltered, with its own hash
 *     (AC-M1-07). So the name field is not cosmetic: a typo in it starts a
 *     new series instead of correcting the old one. The screen offers the
 *     existing names rather than leaving the operator to retype one.
 *
 *   · **Publishing takes no recipient list.** The endpoint accepts one; this
 *     does not send one. The recipients are the client's own active portal
 *     users plus the cc/bcc configured for that report type, both decided
 *     elsewhere and deliberately. A free-text address field here would be a
 *     way to send a client's findings anywhere, with none of the controls
 *     the configured lists carry — the same reasoning that leaves the test
 *     notification endpoint with no recipient field at all.
 *
 *   · **Publishing is once.** The server refuses a second send of the same
 *     issued report, because a client who receives a report twice reads the
 *     second one as a correction. A *failed* delivery may be retried —
 *     nothing arrived, so nothing is re-sent — and that is the only case
 *     where the screen offers the control again.
 *
 *   · **A template version is immutable too.** There is no PATCH for a
 *     template's content: changing which sections it carries means
 *     publishing a new version, and reports already issued keep rendering
 *     from the version that produced them. The "edit" control therefore
 *     says what it does.
 *
 * `report.generate` is every operator role; `report.publish` and
 * `report_template.edit` are super_admin and operator_admin. Every endpoint
 * re-checks on the call, whatever the screen drew (FR-RBAC-02).
 */

import { redirect } from "next/navigation";
import { post } from "./api";
import { failure, localeOf, refuse, safeBack } from "./formResult";

/** Where a report action may return the viewer to.
 *
 *  Two screens: the reports list, where a report is generated, inspected and
 *  sent, and the templates screen under admin. */
function returnTo(locale: string, form: FormData): string {
  return safeBack(
    form.get("return"),
    [`/${locale}/console/reports`, `/${locale}/console/admin/templates`],
    `/${locale}/console/reports`,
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
const list = (form: FormData, field: string) =>
  form.getAll(field).map((v) => String(v).trim()).filter(Boolean);

/** The template's own section list, round-tripped through a hidden field.
 *  Null when it did not survive the trip, which the caller refuses on. */
function parseSections(raw: string): Array<Record<string, unknown>> | null {
  try {
    const parsed: unknown = JSON.parse(raw || "null");
    return Array.isArray(parsed) && parsed.length
      ? (parsed as Array<Record<string, unknown>>)
      : null;
  } catch {
    return null;
  }
}

/* ── Reports ───────────────────────────────────────────────────────────── */

/**
 * Generate a report (AC-M1-06, AC-M1-07).
 *
 * Every field is posted as given. The period is two dates rather than a
 * month-or-quarter preset, because the endpoint takes two dates and a preset
 * this layer expanded would be a second calendar to disagree with the
 * server's — and an arbitrary period is something the API supports and a
 * preset list would have hidden.
 *
 * Three refusals are the server's and arrive in its own wording: a period
 * that ends before it starts, an unknown mode, and an unknown tenant. None
 * is re-checked here.
 *
 * `useAgent` off is a real choice, not a fallback. With it on, the executive
 * summary is drafted by the reporting agent and the report is still issued
 * if the provider is unreachable — the deterministic summary is written
 * instead, and the report says which it is. FR-AI keeps the agent
 * reasoning-only: it drafts prose, and nothing it returns changes a
 * severity, a metric or a case.
 *
 * At least one format is required. A report with no artefact is a row
 * nobody can read, and the endpoint's default would quietly produce all
 * three rather than the none the operator asked for.
 */
export async function generateReportAction(form: FormData): Promise<void> {
  const formats = list(form, "formats");
  const panel = "&act=generate";

  if (!formats.length) {
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        "Choose at least one format. A report with no file is one nobody can read.",
        "اختر صيغة واحدة على الأقل. التقرير بلا ملف لا يمكن قراءته.",
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post("/reports/generate", {
        tenantId: text(form, "tenantId"),
        name: text(form, "name"),
        periodStart: text(form, "periodStart"),
        periodEnd: text(form, "periodEnd"),
        mode: text(form, "mode") || "detailed",
        language: text(form, "language") || "en",
        useAgent: flag(form, "useAgent"),
        formats,
      }),
    panel,
  );
}

/**
 * Send an issued report to its recipients (§3.3 `report.publish`).
 *
 * A one-control form, because there is nothing to fill in: who receives a
 * report is configured per client and per report type, and this is the press
 * that sends it to them. See the note at the top of this file for why no
 * recipient field is offered.
 *
 * The body is empty rather than absent so the endpoint's `recipients: null`
 * default applies — that default is "every active portal user of this
 * client", and a client with none is refused in those words rather than
 * silently sending to nobody.
 */
export async function publishReportAction(form: FormData): Promise<void> {
  const reportId = id(form, "reportId");
  await act(
    form,
    () => post(`/reports/${reportId}/publish`, {}),
    `&act=report&id=${reportId}`,
  );
}

/* ── Templates (FR-ADM-04) ─────────────────────────────────────────────── */

/**
 * Create a report template.
 *
 * The server publishes version 1.0 of it in the same breath, with the
 * default section list — a template with no version cannot render anything,
 * so a template that existed in a contentless state would be a row waiting
 * to fail at generation time.
 *
 * It is created *unassigned*. Assignment is the separate decision below,
 * because a template reaching a client's reports is a different act from a
 * template existing, and doing both in one press is how a half-written
 * template ends up producing somebody's monthly report.
 */
export async function createTemplateAction(form: FormData): Promise<void> {
  const languages = list(form, "languages");
  const panel = "&act=template-new";

  if (!languages.length) {
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        "Choose at least one language for the template to render in.",
        "اختر لغة واحدة على الأقل ليُصاغ بها القالب.",
        panel,
      ),
    );
  }

  await act(
    form,
    () =>
      post("/reports/templates", {
        name: text(form, "name"),
        nameAr: text(form, "nameAr"),
        mode: text(form, "mode") || "both",
        languages,
      }),
    panel,
  );
}

/**
 * Publish a new version of a template (AC-M1-07).
 *
 * This is the only way a template's content changes. Versions are immutable
 * — the model refuses a second save outright — so reports already issued
 * keep rendering from the version that produced them, which is what makes a
 * year-old report still look like a year-old report.
 *
 * The section list travels as the version's current JSON in a hidden field,
 * with the checkboxes deciding only `included`. That is deliberate: the
 * ids, both labels and the locked flags are the server's own, and rebuilding
 * them from the form would mean the screen inventing a section the template
 * does not have. The server forces locked sections back on regardless, so
 * the checkbox for one is drawn as a statement rather than a control.
 */
export async function publishTemplateVersionAction(form: FormData): Promise<void> {
  const templateId = id(form, "templateId");
  const panel = `&act=sections&id=${templateId}`;

  const sections = parseSections(text(form, "sections"));
  if (sections === null) {
    /* The field is the server's own payload round-tripped through the form,
       so this is unreachable short of a hand-built post. Refused rather
       than sent as an empty list, which would publish a version with no
       sections at all. */
    redirect(
      refuse(
        returnTo(localeOf(form), form),
        "The section list did not arrive intact. Reload the screen and try again.",
        "لم تصل قائمة الأقسام سليمة. أعد تحميل الشاشة وحاول مرة أخرى.",
        panel,
      ),
    );
  }

  const included = new Set(list(form, "included"));

  await act(
    form,
    () =>
      post(`/reports/templates/${templateId}/versions`, {
        sections: sections.map((section) => ({
          ...section,
          included: included.has(String(section.id)),
        })),
        label: text(form, "label"),
        notes: text(form, "notes"),
      }),
    panel,
  );
}

/**
 * Set which clients a template renders reports for.
 *
 * Replaces rather than adds — the endpoint calls `.set()` — so the panel is
 * the whole list with the current assignment ticked, and un-assigning is the
 * same control as assigning. A panel that only ever added would leave no way
 * to take a template off a client.
 *
 * An empty list is a legitimate submission: it un-assigns the template
 * everywhere, after which it is still published and still renders nothing
 * until somebody assigns it again.
 */
export async function assignTemplateAction(form: FormData): Promise<void> {
  const templateId = id(form, "templateId");
  await act(
    form,
    () =>
      post(`/reports/templates/${templateId}/assign`, {
        tenantIds: list(form, "tenantIds"),
      }),
    `&act=assign&id=${templateId}`,
  );
}
