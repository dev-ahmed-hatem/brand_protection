import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type { ReportDetail, ReportInstance, ReportSection, Tenant } from "@/lib/types";
import type { ReportTemplateRow } from "@/lib/data";
import { reportDownloadHref } from "@/lib/data";
import { fmtBytes, fmtDate, fmtDateTime, fmtNum, lri, shortHash } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  FieldLabel,
  Hash,
  Input,
  Note,
  Num,
  Select,
  StatusPill,
  Tag,
  TenantMark,
  Textarea,
} from "@/components/ui/primitives";
import { ActionButton, Context, Panel, Submit } from "@/components/domain/formShell";
import { IconDownload, IconLock, IconMail } from "@/components/chrome/icons";
import {
  assignTemplateAction,
  createTemplateAction,
  generateReportAction,
  publishReportAction,
  publishTemplateVersionAction,
} from "@/lib/reportActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Issuing a report, sending it, and shaping the template it renders from.
 *
 * Everything on these screens is a create. There is no form here that edits
 * anything, because nothing in reporting is editable: an issued report is
 * immutable, a template version is immutable, and a correction to either is
 * a new one with the old one still retrievable (AC-M1-07). Where that makes
 * a control absent — no Edit, no Re-send — the screen says so in words
 * rather than drawing a button that would be refused.
 *
 * Three things here are worth knowing before changing them.
 *
 *   · **The report name is the versioning key.** Generating with a name
 *     this client already has produces the next version of *that* report and
 *     supersedes it; a different name starts a new series. So the name field
 *     offers the client's existing names through a `<datalist>` — plain
 *     HTML, no script — and says what reusing one does.
 *   · **Publication has three states, not two.** Not sent; sent; and sent
 *     but not delivered. The third is the one that matters: the server
 *     refuses a second send of a delivered report and allows a retry of a
 *     failed one, so the control appears exactly when retrying is honest.
 *   · **Downloads are links, not actions.** A report artefact is a file
 *     served by a GET that verifies its hash before writing a byte, so the
 *     control is an `<a download>` through the same-origin API proxy. A
 *     server action cannot hand a browser a file.
 *
 * Nothing here authorises anything. `report.generate`, `report.publish` and
 * `report_template.edit` are re-checked on every call (FR-RBAC-02); where a
 * control is drawn disabled, the capability is named next to it.
 * ───────────────────────────────────────────────────────────────────────── */

const MODES = ["detailed", "executive_summary"] as const;
const FORMATS = ["pdf", "csv", "xlsx"] as const;
const TEMPLATE_MODES = ["both", "detailed", "executive_summary"] as const;

/* ── Generation ────────────────────────────────────────────────────────── */

/**
 * The generation form, inline on the reports screen rather than in a modal.
 *
 * Inline because in a demo a modal hides the thing it is about, and because
 * the list underneath is half the form's context: the existing report names
 * are what an operator picks from when the intent is "correct last month's".
 *
 * The period is two dates. The API takes two dates, and a month-or-quarter
 * preset would either need script to expand or a second calendar in this
 * layer to disagree with the server's — while hiding the arbitrary period
 * the API actually supports. They are pre-filled with the previous whole
 * month, which is what a monthly report covers.
 *
 * There is no template field. Which template a report renders from is
 * resolved server-side from the client's assignment, and the issued report
 * records the version that produced it — visible in the table and in the
 * detail panel afterwards. A select here would have been a choice the
 * endpoint does not accept.
 */
export function GenerateReportForm({
  tenants,
  reports,
  templates,
  period,
  t,
  locale,
  back,
  error,
}: {
  tenants: Tenant[];
  /** Every report the viewer can see, for the name suggestions. */
  reports: ReportInstance[];
  templates: ReportTemplateRow[];
  /** The default period: the previous whole month, as two ISO dates. */
  period: { start: string; end: string };
  t: T;
  locale: Locale;
  back: string;
  error?: string;
}) {
  const ar = locale === "ar";

  /* The newest version of each distinct name, so the list reads as "the
     reports that exist" rather than one entry per version of each. */
  const names = [...new Map(reports.map((r) => [r.name, r])).values()];

  const assignedCount = templates.filter((tpl) => tpl.assignedTo.length).length;

  return (
    <Card>
      <CardHead title={t("reports.newReport")} caption={t("reports.generateHint")} dense />
      <CardBody className="flex flex-col gap-4 px-5 py-4">
        {error ? <Note tone="bad">{error}</Note> : null}

        <form action={generateReportAction} className="flex flex-col gap-4">
          <Context locale={locale} back={back} />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex flex-col gap-1.5 lg:col-span-2">
              <FieldLabel hint={t("reports.nameHint")}>{t("reports.name")}</FieldLabel>
              <Input
                name="name"
                required
                maxLength={200}
                list="report-names"
                placeholder={t("reports.namePlaceholder")}
              />
              {/* Plain HTML suggestions. Picking one supersedes that report;
                  typing something new starts its own version series. */}
              <datalist id="report-names">
                {names.map((r) => (
                  <option key={r.id} value={r.name} />
                ))}
              </datalist>
            </label>

            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("cases.tenant")}</FieldLabel>
              {/* No default. A report generated against the wrong client is
                  sent to the wrong client, so the operator names it. */}
              <Select
                name="tenantId"
                required
                options={[
                  { value: "", label: t("reports.chooseTenant") },
                  ...tenants.map((x) => ({
                    value: x.id,
                    label: ar ? x.nameAr : x.name,
                  })),
                ]}
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("reports.language")}</FieldLabel>
              <Select
                name="language"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </label>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {/* One group, two fields: a range read as a range, and the
                hint on the group rather than on the first of the pair —
                hanging it off one label alone pushed that input a line
                lower than its partner. */}
            <div className="flex flex-col gap-1.5 lg:col-span-2">
              <FieldLabel hint={t("reports.periodHint")}>{t("reports.period")}</FieldLabel>
              <div className="grid grid-cols-2 gap-3">
                <label className="flex items-center gap-2">
                  <span className="label shrink-0">{t("common.from")}</span>
                  <Input name="periodStart" type="date" value={period.start} required />
                </label>
                <label className="flex items-center gap-2">
                  <span className="label shrink-0">{t("common.to")}</span>
                  <Input name="periodEnd" type="date" value={period.end} required />
                </label>
              </div>
            </div>

            <fieldset className="flex flex-col gap-1.5 lg:col-span-2">
              <legend className="contents">
                <FieldLabel hint={t("reports.formatsHint")}>
                  {t("reports.formats")}
                </FieldLabel>
              </legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1.5">
                {FORMATS.map((f) => (
                  <label key={f} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      name="formats"
                      value={f}
                      defaultChecked
                      className="accent-accent"
                    />
                    <Tag mono>{f}</Tag>
                  </label>
                ))}
              </div>
            </fieldset>
          </div>

          <fieldset className="flex flex-col gap-2">
            <legend className="contents">
              <FieldLabel>{t("reports.mode")}</FieldLabel>
            </legend>
            <div className="flex flex-wrap gap-2">
              {MODES.map((mode, i) => (
                <label
                  key={mode}
                  className={cn(
                    "t-fast flex min-w-0 flex-1 cursor-pointer flex-col gap-0.5 rounded-sm border px-3 py-2",
                    "border-border bg-surface hover:border-border-strong",
                    "has-[:checked]:border-accent has-[:checked]:bg-accent-subtle",
                  )}
                >
                  <span className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      name="mode"
                      value={mode}
                      defaultChecked={i === 0}
                      className="size-3.5 accent-[var(--color-accent)]"
                    />
                    <span className="text-body font-medium text-ink">
                      {t(`templates.modes.${mode}`)}
                    </span>
                  </span>
                  <span className="ps-5 text-meta leading-snug text-ink-3">
                    {mode === "detailed"
                      ? t("reports.detailedHint")
                      : t("reports.executiveHint")}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>

          {/* FR-AI — the agent drafts the summary prose and nothing else.
              Off is a real choice; so is the report still being issued when
              the provider is unreachable, with the deterministic summary in
              its place. */}
          <label className="flex items-baseline gap-2">
            <input
              type="checkbox"
              name="useAgent"
              value="1"
              defaultChecked
              className="accent-accent"
            />
            <span className="flex min-w-0 flex-col">
              <span className="text-ui text-ink">{t("reports.useAgent")}</span>
              <span className="text-meta leading-snug text-ink-3">
                {t("reports.useAgentHint")}
              </span>
            </span>
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
            <span className="min-w-0 text-meta leading-snug text-ink-3">
              {t("reports.templateResolved")}{" "}
              <Link
                href={`/${locale}/console/admin/templates`}
                className="font-medium text-accent-text hover:underline"
              >
                {t("templates.title")}
              </Link>
              {assignedCount ? (
                <>
                  {" · "}
                  {/* The count and its label are separate runs: `.num`
                      forces LTR, which would reorder the Arabic word if it
                      sat inside. Same reason the recipient counts below are
                      built this way. */}
                  <span className="label">{t("reports.templatesWithClients")}</span>{" "}
                  <Num>{fmtNum(assignedCount, locale)}</Num>
                </>
              ) : null}
            </span>
            <Button type="submit" variant="primary" size="sm">
              {t("common.generate")}
            </Button>
          </div>
        </form>

        <Note tone="accent">{t("reports.immutableHint")}</Note>
      </CardBody>
    </Card>
  );
}

/* ── One report ────────────────────────────────────────────────────────── */

/**
 * A report's artefacts, its publication state and its earlier versions.
 *
 * This panel is where the three facts that make a report evidence rather
 * than a document live together: each file's own hash and byte size, the
 * version chain behind it, and whether it has been sent. The table above it
 * has forty rows and room for none of that.
 *
 * The publish control is the interesting part. Three states:
 *
 *   · **never sent** — the control, with who it goes to stated next to it.
 *   · **sent** — no control, and a line saying when and to how many. An
 *     issued report is never re-sent; the server refuses a second send, so
 *     drawing the button would be drawing a refusal.
 *   · **sent, not delivered** — the control again, labelled as a retry,
 *     with the transport's own error. Nothing arrived, so nothing is being
 *     re-sent.
 */
export function ReportDetailPanel({
  report,
  tenant,
  t,
  locale,
  back,
  closeHref,
  error,
  canPublish,
}: {
  report: ReportDetail;
  tenant: Tenant | undefined;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
  canPublish: boolean;
}) {
  const ar = locale === "ar";
  const failed = report.deliveryStatus === "failed";
  const sent = Boolean(report.publishedAt) && !failed;

  return (
    <Panel
      title={report.name}
      hint={
        tenant
          ? `${ar ? tenant.nameAr : tenant.name} · v${report.version}`
          : `v${report.version}`
      }
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <span className="flex items-center gap-1.5">
          <span className="label">{t("reports.period")}</span>
          <DateText className="text-body text-ink-2">
            {fmtDate(report.periodStart, locale)} — {fmtDate(report.periodEnd, locale)}
          </DateText>
        </span>
        <span className="flex items-center gap-1.5">
          <span className="label">{t("reports.coveredCases")}</span>
          <Num className="text-body text-ink-2">{fmtNum(report.coveredCases, locale)}</Num>
        </span>
        <span className="flex items-center gap-1.5">
          <span className="label">{t("reports.templateVersion")}</span>
          <span className="ident text-body text-ink-2">
            {report.template} {report.templateVersion}
          </span>
        </span>
        <Hash sha={report.sha256} verified label={t("caseDetail.contentHash")} />
      </div>

      {/* FR-CAP-03 — a report citing evidence that no longer verifies is not
          presented as clean. */}
      {report.evidenceVerified ? null : (
        <Note tone="bad">{t("reports.evidenceUnverified")}</Note>
      )}

      {/* ── Artefacts ───────────────────────────────────────────────── */}
      <div className="flex flex-col gap-1.5">
        <FieldLabel hint={t("reports.artifactsHint")}>{t("reports.artifacts")}</FieldLabel>
        <ul className="flex flex-col">
          {report.artifacts.map((a) => (
            <li
              key={a.id}
              className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-border-subtle py-2 last:border-0"
            >
              <Tag mono>{a.format}</Tag>
              <Num className="text-meta text-ink-3">{fmtBytes(a.byteSize, locale)}</Num>
              <span className="ident min-w-0 flex-1 truncate text-meta text-ink-3">
                {shortHash(a.sha256)}
              </span>
              {/* A link, not a form: the response is a file. `download`
                  asks the browser to save rather than navigate, and the
                  endpoint re-verifies the hash before serving it. */}
              <a
                href={reportDownloadHref(report.id, a.format)}
                download
                className="tap press t-fast inline-flex h-7 items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border border-border bg-surface px-2.5 text-body font-medium text-ink shadow-xs hover:border-border-strong hover:bg-sunken"
              >
                <IconDownload className="size-4" />
                {t("common.download")}
              </a>
            </li>
          ))}
        </ul>
      </div>

      {/* ── Publication ─────────────────────────────────────────────── */}
      <div className="flex flex-col gap-2 border-t border-border pt-3.5">
        <FieldLabel>{t("reports.publication")}</FieldLabel>

        {sent ? (
          <>
            {/* Label and value as separate runs throughout, with the flex
                gap doing the separating. A neutral character between two
                numbers resolves to the paragraph direction and swaps them in
                Arabic; a word inside `.num` gets forced LTR. Both are
                avoided by not mixing them in one run. */}
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-body text-ink-2">
              <IconMail className="size-4 shrink-0 text-ok" />
              <span className="flex items-center gap-1.5">
                <span className="label">{t("reports.recipients")}</span>
                <Num>{fmtNum(report.recipientCount, locale)}</Num>
              </span>
              <span className="flex items-center gap-1.5">
                <span className="label">{t("reports.copied")}</span>
                <Num>{fmtNum(report.ccCount, locale)}</Num>
              </span>
              <DateText>{fmtDateTime(report.publishedAt!, locale)}</DateText>
            </p>
            <Note tone="good">{t("reports.neverResent")}</Note>
            {report.deliverySandbox ? (
              <Note tone="warn">{t("reports.sandboxDelivery")}</Note>
            ) : null}
          </>
        ) : (
          <>
            {failed ? <Note tone="bad">{report.deliveryError}</Note> : null}
            <p className="text-body text-ink-3">{t("reports.recipientsAre")}</p>
            {report.status === "issued" ? (
              <span className="flex flex-wrap items-center gap-2">
                <ActionButton
                  action={publishReportAction}
                  fields={{ reportId: report.id }}
                  locale={locale}
                  back={back}
                  label={failed ? t("reports.retrySend") : t("reports.publish")}
                  variant="primary"
                  disabled={!canPublish}
                  title={
                    canPublish
                      ? undefined
                      : lri(t("actions.needsCapability", { capability: "report.publish" }))
                  }
                />
                {canPublish ? null : (
                  <span className="text-meta text-ink-3">
                    {t("actions.needsCapability", { capability: "report.publish" })}
                  </span>
                )}
              </span>
            ) : (
              /* A superseded version is not sendable, and the reason is the
                 point: the version that replaced it is the current one. */
              <Note tone="neutral">{t("reports.supersededNotSendable")}</Note>
            )}
          </>
        )}
      </div>

      {/* ── Version history (AC-M1-07) ──────────────────────────────── */}
      {report.history.length ? (
        <div className="flex flex-col gap-1.5 border-t border-border pt-3.5">
          <FieldLabel hint={t("reports.historyHint")}>{t("reports.history")}</FieldLabel>
          <ul className="flex flex-col">
            {report.history.map((h) => (
              <li
                key={h.id}
                className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-border-subtle py-2 last:border-0"
              >
                <Num className="text-body font-medium text-ink-2">v{h.version}</Num>
                <StatusPill
                  tone={h.status === "issued" ? "ok" : "idle"}
                  label={h.status === "issued" ? t("reports.issued") : t("reports.superseded")}
                />
                <DateText className="text-meta text-ink-3">
                  {fmtDateTime(h.generatedAt, locale)}
                </DateText>
                <span className="min-w-0 flex-1" />
                <span className="flex flex-wrap gap-1.5">
                  {h.formats.map((f) => (
                    <a
                      key={f}
                      href={reportDownloadHref(h.id, f)}
                      download
                      className="t-fast rounded-xs border border-border bg-sunken px-1.5 py-px font-mono text-micro font-semibold uppercase text-ink-2 hover:border-border-strong hover:text-ink"
                    >
                      {f}
                    </a>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Panel>
  );
}

/* ── Templates (FR-ADM-04) ─────────────────────────────────────────────── */

/**
 * Create a template.
 *
 * The section list is shown as a read-out rather than offered: the server
 * publishes version 1.0 with the default sections, and the decision about
 * which to keep belongs to the version form on the card afterwards. Showing
 * them anyway answers the question the panel otherwise raises — what will
 * actually be in it — and marks the three that cannot be removed.
 */
export function NewTemplatePanel({
  sections,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  sections: ReportSection[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={t("templates.newTemplate")}
      hint={t("templates.newTemplateHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={createTemplateAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("templates.name")}</FieldLabel>
            <Input name="name" required maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            {/* Both names, for the reason every other screen takes both: the
                product renders Arabic from its own field rather than
                transliterating the English one. */}
            <FieldLabel>{t("templates.nameAr")}</FieldLabel>
            <Input name="nameAr" maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("templates.modeHint")}>{t("reports.mode")}</FieldLabel>
            <Select
              name="mode"
              options={TEMPLATE_MODES.map((m) => ({
                value: m,
                label: t(`templates.modes.${m}`),
              }))}
            />
          </label>
          <fieldset className="flex flex-col gap-1.5">
            <legend className="contents">
              <FieldLabel hint={t("templates.languagesHint")}>
                {t("templates.languages")}
              </FieldLabel>
            </legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1.5">
              {(["en", "ar"] as const).map((l) => (
                <label key={l} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    name="languages"
                    value={l}
                    defaultChecked
                    className="accent-accent"
                  />
                  <span className="text-body text-ink-2">
                    {l === "en" ? "English" : "العربية"}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        </div>

        <div className="flex flex-col gap-1.5">
          <FieldLabel hint={t("templates.startsWithHint")}>
            {t("templates.startsWith")}
          </FieldLabel>
          <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
            {sections.map((sec) => (
              <li key={sec.id} className="flex items-center gap-1.5">
                {sec.locked ? (
                  <IconLock className="size-3.5 shrink-0 text-med-ink" />
                ) : null}
                <span className="text-body text-ink-2">{ar ? sec.labelAr : sec.label}</span>
              </li>
            ))}
          </ul>
        </div>

        <Note tone="neutral">{t("templates.createdUnassigned")}</Note>
        <Submit label={t("templates.create")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/**
 * Which sections a template carries, published as a new version.
 *
 * Lives on the card rather than in a panel: the section list *is* the card's
 * content, and a panel would have shown the same list twice. The card is the
 * form.
 *
 * The locked sections are drawn as statements, not controls — no checkbox,
 * the lock icon and the word "required". The server forces them back on
 * before writing the version anyway, so a checkbox that could be cleared
 * would be a control that lies.
 *
 * The whole current section list travels as JSON in a hidden field. The ids
 * and both labels are the server's; the checkboxes decide only which are
 * included, which is the only part of a section a person chooses.
 */
export function TemplateVersionForm({
  template,
  t,
  locale,
  back,
}: {
  template: ReportTemplateRow;
  t: T;
  locale: Locale;
  back: string;
}) {
  const ar = locale === "ar";
  const nextLabel = suggestLabel(template.version);

  return (
    <form action={publishTemplateVersionAction} className="flex flex-col gap-4">
      <Context locale={locale} back={back} />
      <input type="hidden" name="templateId" value={template.id} />
      <input type="hidden" name="sections" value={JSON.stringify(template.sections)} />

      <div className="flex flex-col gap-1.5">
        <span className="label">{t("templates.sections")}</span>
        <ul className="flex flex-col">
          {template.sections.map((sec) => (
            <li
              key={sec.id}
              className="flex items-center gap-2.5 border-b border-border-subtle py-2 last:border-0"
            >
              {sec.locked ? (
                <>
                  {/* A spacer the width of a checkbox, so a locked label
                      sits on the same left edge as a tickable one rather
                      than a few pixels out. */}
                  <span aria-hidden className="size-3.5 shrink-0" />
                  <span className="min-w-0 flex-1 truncate text-body text-ink">
                    {ar ? sec.labelAr : sec.label}
                  </span>
                  <span
                    className="flex shrink-0 items-center gap-1.5 text-meta font-medium text-med-ink"
                    title={lri(t("templates.sectionsHint"))}
                  >
                    <IconLock className="size-3.5" />
                    {t("common.required")}
                  </span>
                </>
              ) : (
                <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    name="included"
                    value={sec.id}
                    defaultChecked={sec.included}
                    className="accent-accent"
                  />
                  <span className="min-w-0 flex-1 truncate text-body text-ink">
                    {ar ? sec.labelAr : sec.label}
                  </span>
                </label>
              )}
            </li>
          ))}
        </ul>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-[110px_1fr]">
        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("reports.version")}</FieldLabel>
          <Input name="label" value={nextLabel} mono maxLength={20} />
        </label>
        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("templates.notesHint")}>{t("templates.notes")}</FieldLabel>
          <Textarea name="notes" rows={2} maxLength={2000} />
        </label>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-1.5 text-meta leading-snug text-ink-3">
          <span className="label">{t("templates.versionsPublished")}</span>
          <Num>{fmtNum(template.versionCount, locale)}</Num>
        </span>
        <Button type="submit" variant="primary" size="sm">
          {t("templates.publish")}
        </Button>
      </div>
    </form>
  );
}

/**
 * Which clients a template renders reports for.
 *
 * The whole list with the current assignment ticked, because the endpoint
 * replaces rather than adds: un-assigning is this same control with a box
 * cleared. A panel that only added would leave no way to take a template off
 * a client, which is the one thing an operator reaches for when a template
 * turns out to be wrong for someone.
 */
export function AssignTemplatePanel({
  template,
  tenants,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  template: ReportTemplateRow;
  tenants: Tenant[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={t("templates.assignedTo")}
      hint={ar ? template.nameAr : template.name}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={assignTemplateAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="templateId" value={template.id} />

        <fieldset className="flex flex-col gap-1.5">
          <legend className="contents">
            <FieldLabel hint={t("templates.assignHint")}>{t("admin.tenantsTitle")}</FieldLabel>
          </legend>
          <ul className="flex flex-col">
            {tenants.map((x) => (
              <li key={x.id} className="border-b border-border-subtle py-2 last:border-0">
                <label className="flex cursor-pointer items-center gap-2.5">
                  <input
                    type="checkbox"
                    name="tenantIds"
                    value={x.id}
                    defaultChecked={template.assignedTo.includes(x.id)}
                    className="accent-accent"
                  />
                  <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                  <span className="min-w-0 flex-1 truncate text-body text-ink">
                    {ar ? x.nameAr : x.name}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>

        <Note tone="neutral">{t("templates.assignNote")}</Note>
        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** The next version label, suggested from the current one.
 *
 *  A suggestion and nothing more — the field is editable and the server
 *  falls back to `<n>.0` when it is left empty, so this never decides
 *  anything. "4.2" suggests "4.3"; anything it cannot read it leaves alone
 *  rather than guessing. */
function suggestLabel(current: string): string {
  const match = /^(\d+)\.(\d+)$/.exec(current.trim());
  if (!match) return "";
  return `${match[1]}.${Number(match[2]) + 1}`;
}
