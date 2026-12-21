import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type { Case, CaseState, ExportJob, Severity, Tenant } from "@/lib/types";
import { fmtDateTime, fmtNum, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  cn,
  DateText,
  FieldLabel,
  Input,
  LinkButton,
  Note,
  Num,
  Select,
  StatusPill,
  Tag,
  Textarea,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import { bulkCaseAction, requestExportAction } from "@/lib/bulkActions";
import { IconCheck, IconDownload } from "@/components/chrome/icons";

/* ─────────────────────────────────────────────────────────────────────────
 * Acting on a list: selecting rows, applying one decision to them, and
 * taking the view away as a file.
 *
 * **The selection is a link, not a checkbox.** Each row's control is an
 * anchor that toggles its id in `?sel=`, drawn as a checkbox. A real
 * `<input type="checkbox">` outside a form does nothing without script, and
 * inside one it would need a submit on change — so the thing that looks like
 * a checkbox here behaves like every other filter chip on the screen, and
 * the selection is consequently shareable, survives a reload, and needs no
 * hydration. `aria-pressed` says what it actually is to a screen reader:
 * a toggle, not a navigation.
 *
 * **Select-all means this page.** The table pages at twenty-five and the
 * filtered set is often hundreds; a control that silently selected four
 * hundred rows and then closed them is not a control anybody can supervise.
 * The label counts what it will select.
 *
 * **A bulk result is two numbers, not a success.** `bulk_action` applies
 * what it can and names what it refused (FR-CASE-08) — closing nine of ten
 * is the useful outcome. The refused cases come back still selected, so what
 * is left on screen is exactly what still needs dealing with.
 * ───────────────────────────────────────────────────────────────────────── */

/** The bulk actions, and what each one needs typed. */
export const BULK_ACTIONS = [
  "assign",
  "change_severity",
  "close_false_positive",
  "close_no_action",
] as const;

export type BulkActionName = (typeof BULK_ACTIONS)[number];

const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "informational"];

/* ── Selecting ────────────────────────────────────────────────────────── */

export function SelectCell({
  href,
  selected,
  label,
}: {
  href: string;
  selected: boolean;
  label: string;
}) {
  return (
    <Link
      href={href}
      role="button"
      aria-pressed={selected}
      aria-label={label}
      className="tap inline-flex items-center justify-center p-1"
    >
      <span
        className={cn(
          "t-fast flex size-[15px] items-center justify-center rounded-xs border",
          selected
            ? "border-transparent bg-accent text-accent-on"
            : "border-border-strong bg-surface hover:border-accent",
        )}
      >
        {selected ? <IconCheck className="size-3" /> : null}
      </span>
    </Link>
  );
}

/**
 * The bar that appears once something is selected.
 *
 * Not a toolbar that is always there: a row of disabled buttons above an
 * empty selection teaches people that the buttons are decorative. It also
 * states the count rather than the word "selected", because the count is the
 * thing that makes somebody notice they are about to close forty cases.
 */
export function BulkBar({
  count,
  openHref,
  clearHref,
  canWork,
  t,
  locale,
}: {
  count: number;
  openHref: (action: BulkActionName) => string;
  clearHref: string;
  /** `case.work`. The server re-checks on the call; this decides whether the
   *  controls are drawn or the reason is. */
  canWork: boolean;
  t: T;
  locale: Locale;
}) {
  return (
    <Card className="border-accent-border">
      <CardBody className="flex flex-wrap items-center gap-x-4 gap-y-2.5 px-4 py-3">
        <span className="flex items-center gap-2">
          <Num className="text-ui font-semibold text-ink">{fmtNum(count, locale)}</Num>
          <span className="text-body text-ink-2">{t("bulk.selected")}</span>
        </span>

        {canWork ? (
          <span className="flex flex-wrap items-center gap-1.5">
            {BULK_ACTIONS.map((action) => (
              <Link
                key={action}
                href={openHref(action)}
                className="tap press t-fast inline-flex h-7 items-center justify-center whitespace-nowrap rounded-sm border border-border bg-surface px-2.5 text-body font-medium text-ink shadow-xs hover:border-border-strong hover:bg-sunken"
              >
                {t(`bulk.actions.${action}`)}
              </Link>
            ))}
          </span>
        ) : (
          /* The capability is the server's. Saying which one is missing is
             more useful than a row of controls that would each be refused. */
          <Note tone="neutral">{t("bulk.notPermitted")}</Note>
        )}

        <Link
          href={clearHref}
          className="ms-auto text-body font-medium text-ink-3 hover:text-ink hover:underline"
        >
          {t("bulk.clear")}
        </Link>
      </CardBody>
    </Card>
  );
}

/* ── Applying ─────────────────────────────────────────────────────────── */

/**
 * One decision, applied to the selected cases.
 *
 * The cases travel as hidden fields rather than being re-read from the URL
 * by the action, so what is posted is what the panel said it would act on —
 * a selection that changed in another tab does not quietly widen this press.
 *
 * Every action here except `assign` writes a reason into each case's history
 * and into the client's report, which is why the field says so rather than
 * being labelled "note".
 */
export function BulkPanel({
  action,
  caseIds,
  cases,
  assignees,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  action: BulkActionName;
  caseIds: string[];
  /** The selected cases, for the summary. Only those on the current page are
   *  resolvable, which the summary says rather than hides. */
  cases: Case[];
  assignees: Array<{ id: string; name: string }>;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const unresolved = caseIds.length - cases.length;

  return (
    <Panel
      title={t(`bulk.titles.${action}`, { n: fmtNum(caseIds.length, locale) })}
      hint={t(`bulk.hints.${action}`)}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={bulkCaseAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="action" value={action} />
        {caseIds.map((id) => (
          <input key={id} type="hidden" name="caseIds" value={id} />
        ))}

        {/* What is about to move, named. A count alone is the one thing
            nobody can check before pressing. */}
        <div className="flex flex-col gap-1.5">
          <span className="label">{t("bulk.affected")}</span>
          <ul className="flex flex-wrap gap-1.5">
            {cases.map((c) => (
              <li key={c.id}>
                <Tag mono>{c.ref}</Tag>
              </li>
            ))}
            {unresolved > 0 ? (
              <li>
                <Tag tone="warn">
                  {t("bulk.onOtherPages", { n: fmtNum(unresolved, locale) })}
                </Tag>
              </li>
            ) : null}
          </ul>
        </div>

        {action === "change_severity" ? (
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("bulk.severityHint")}>{t("severity.label")}</FieldLabel>
            <Select
              name="severity"
              value="high"
              required
              options={SEVERITIES.map((s) => ({
                value: s,
                label: t(`severity.${s}`),
              }))}
            />
          </label>
        ) : null}

        {action === "assign" ? (
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("bulk.assigneeHint")}>{t("cases.assignee")}</FieldLabel>
            <Select
              name="assigneeId"
              value=""
              options={[
                { value: "", label: t("cases.unassigned") },
                ...assignees.map((u) => ({ value: u.id, label: u.name })),
              ]}
            />
          </label>
        ) : null}

        {action === "assign" ? null : (
          <>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("actions.reasonHint")}>{t("actions.reason")}</FieldLabel>
              <Textarea name="reason" rows={3} required maxLength={2000} />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("bulk.reasonArHint")}>{t("bulk.reasonAr")}</FieldLabel>
              <Textarea name="reasonAr" rows={2} maxLength={2000} />
            </label>
          </>
        )}

        {/* The property people assume is the other way round. */}
        <Note tone="accent">{t("bulk.partialHint")}</Note>
        {action === "close_false_positive" ? (
          <Note tone="warn">{t("bulk.suppressHint")}</Note>
        ) : null}

        <Submit
          label={t(`bulk.actions.${action}`)}
          t={t}
          closeHref={closeHref}
          variant={action.startsWith("close") ? "danger" : "primary"}
        />
      </form>
    </Panel>
  );
}

/**
 * How a bulk press divided.
 *
 * Two numbers and a sentence, because partial success is the designed
 * behaviour rather than an edge case. The refused cases are still selected —
 * that is the result, not a leftover — so the sentence says so and the rows
 * beneath show the states that refused them.
 *
 * The per-case reasons do not travel. They are the server's words and they
 * are specific, but they are one per case and a query string is the wrong
 * place for twelve of them; what refused a case is nearly always its state,
 * which is in the row.
 */
export function BulkResult({
  applied,
  refused,
  t,
  locale,
  base,
}: {
  applied: number;
  refused: number;
  t: T;
  locale: Locale;
  base: string;
}) {
  return (
    <Note tone={refused ? "warn" : "good"}>
      <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span>
          {refused
            ? t("bulk.resultPartial", {
                applied: fmtNum(applied, locale),
                refused: fmtNum(refused, locale),
              })
            : t("bulk.resultAll", { applied: fmtNum(applied, locale) })}
        </span>
        <Link href={base} className="font-medium underline hover:no-underline">
          {t("actions.close")}
        </Link>
      </span>
    </Note>
  );
}

/* ── Exporting ────────────────────────────────────────────────────────── */

const KINDS = ["detailed", "summary"] as const;
const FORMATS = ["csv", "xlsx", "json"] as const;

/**
 * Take the current view away as a file (FR-FDB-03).
 *
 * One client, because an export is recorded on one client's chain as a
 * data-access event — what left the platform and who took it — and a file
 * spanning three clients is one nobody can account for afterwards. The
 * picker defaults to the tenant filter when exactly one is active, which is
 * the case the control is usually reached from.
 *
 * The filters travel as hidden fields and are listed in words, because the
 * difference between "the 14 critical open cases I am looking at" and "every
 * case this client has" is the whole of what somebody is about to send
 * onwards.
 */
export function ExportPanel({
  tenants,
  defaultTenantId,
  defaultKind,
  filters,
  filterSummary,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenants: Tenant[];
  defaultTenantId: string;
  defaultKind: (typeof KINDS)[number];
  filters: { severities: Severity[]; states: CaseState[]; openOnly: boolean; q?: string };
  /** The filters in words, built by the screen that owns their labels. */
  filterSummary: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={t("findings.exportTitle")}
      hint={t("findings.exportPanelHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={requestExportAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />

        {/* The filters, posted exactly as the screen is showing them. */}
        {filters.severities.map((s) => (
          <input key={s} type="hidden" name="severities" value={s} />
        ))}
        {filters.states.map((s) => (
          <input key={s} type="hidden" name="states" value={s} />
        ))}
        {filters.openOnly ? <input type="hidden" name="openOnly" value="1" /> : null}
        {filters.q ? <input type="hidden" name="q" value={filters.q} /> : null}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("findings.exportTenantHint")}>{t("cases.tenant")}</FieldLabel>
            <Select
              name="tenantId"
              value={defaultTenantId}
              required
              options={[
                { value: "", label: t("findings.exportChooseTenant") },
                ...tenants.map((x) => ({
                  value: x.id,
                  label: ar ? x.nameAr : x.name,
                })),
              ]}
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("findings.exportKindHint")}>{t("findings.exportKind")}</FieldLabel>
            <Select
              name="kind"
              value={defaultKind}
              options={KINDS.map((k) => ({ value: k, label: t(`findings.kinds.${k}`) }))}
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("findings.exportFormatHint")}>
              {t("findings.exportFormat")}
            </FieldLabel>
            <Select
              name="fmt"
              value="csv"
              options={FORMATS.map((f) => ({ value: f, label: f.toUpperCase() }))}
            />
          </label>
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="label">{t("findings.exportContents")}</span>
          <p className="max-w-[70ch] rounded-e-sm border-s-2 border-s-border-strong bg-sunken/60 px-2.5 py-1.5 text-body leading-relaxed text-ink-2">
            {filterSummary}
          </p>
        </div>

        <Note tone="neutral">{t("findings.exportAsyncHint")}</Note>

        <Submit label={t("findings.exportAction")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

const JOB_TONE = {
  queued: "info",
  running: "info",
  ready: "ok",
  expired: "warn",
  failed: "bad",
} as const;

/**
 * The export a press just queued, read back rather than remembered.
 *
 * It is genuinely asynchronous — queued, built by a worker, then
 * downloadable — so the only honest thing the page can show is the job's
 * current state, re-read on every load. A reload is how you find out it is
 * ready, which is also why the note says so.
 *
 * The download is a link and not a button, because it returns a file and a
 * server action cannot hand a browser one. Same reasoning as the report
 * downloads.
 */
export function ExportResult({
  job,
  downloadHref,
  t,
  locale,
  base,
}: {
  job: ExportJob;
  downloadHref: string;
  t: T;
  locale: Locale;
  base: string;
}) {
  return (
    <Card className="border-accent-border">
      <CardBody className="flex flex-wrap items-center gap-x-5 gap-y-2.5 px-4 py-3">
        <StatusPill
          tone={JOB_TONE[job.status as keyof typeof JOB_TONE] ?? "info"}
          label={t(`findings.jobStatus.${job.status}`)}
        />
        <span className="flex items-center gap-1.5 text-body text-ink-2">
          <span className="label">{t("findings.exportKind")}</span>
          {t(`findings.kinds.${job.kind}`)} · {job.format.toUpperCase()}
        </span>
        {job.rows != null ? (
          <span className="flex items-center gap-1.5 text-body text-ink-2">
            <span className="label">{t("findings.exportRows")}</span>
            <Num>{fmtNum(job.rows, locale)}</Num>
          </span>
        ) : null}
        {job.expiresAt ? (
          <span className="flex items-center gap-1.5 text-meta text-ink-3">
            <span className="label">{t("findings.exportExpires")}</span>
            <DateText>{fmtDateTime(job.expiresAt, locale)}</DateText>
          </span>
        ) : null}

        <span className="ms-auto flex items-center gap-3">
          {job.downloadable ? (
            /* A link, not a button: it returns a file and a server action
               cannot hand a browser one. Same as the report downloads. */
            <LinkButton href={downloadHref} variant="primary" size="sm">
              <IconDownload className="size-[15px]" />
              {t("common.download")}
            </LinkButton>
          ) : (
            <span className="text-body text-ink-3" title={lri(t("findings.exportPendingHint"))}>
              {t("findings.exportPending")}
            </span>
          )}
          <Link href={base} className="text-body font-medium text-ink-3 hover:text-ink hover:underline">
            {t("actions.close")}
          </Link>
        </span>
      </CardBody>
      {job.error ? (
        <CardBody className="border-t border-border-subtle px-4 py-3">
          <Note tone="bad">{job.error}</Note>
        </CardBody>
      ) : null}
    </Card>
  );
}

/* ── Asking in words ──────────────────────────────────────────────────── */

/**
 * The search assistant (FR-AI-03).
 *
 * A question in words becomes a *constrained filter*, never SQL, and the
 * filter is then run through the ordinary authorised query path — so the
 * asker sees only what their role and tenant permit (AC-M2-04). That is the
 * claim, and the panel is built to let it be checked rather than asserted:
 * the filter the model emitted is shown next to the answer.
 *
 * `method="get"` and no action module, because asking is a read. The question
 * lives in the URL, which makes an answer linkable and re-runnable — the same
 * reasoning as a scoring simulation.
 *
 * One client, and the server refuses without one. A filter run across every
 * tenant is the one shape of this feature that could leak between them.
 */
export function SearchPanel({
  question,
  tenants,
  tenantId,
  hidden,
  t,
  locale,
  closeHref,
  error,
}: {
  question: string;
  tenants: Tenant[];
  tenantId: string;
  /** Current params to carry through the GET, so asking does not drop the
   *  view the asker was in. */
  hidden: Array<[string, string]>;
  t: T;
  locale: Locale;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={t("search.title")}
      hint={t("search.hint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form method="get" className="flex flex-col gap-4">
        {hidden.map(([name, value]) => (
          <input key={name} type="hidden" name={name} value={value} />
        ))}
        <input type="hidden" name="ask" value="1" />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_220px]">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("search.questionHint")}>{t("search.question")}</FieldLabel>
            <Input name="question" value={question} placeholder={t("search.placeholder")} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("search.tenantHint")}>{t("cases.tenant")}</FieldLabel>
            <Select
              name="st"
              value={tenantId}
              required
              options={[
                { value: "", label: t("findings.exportChooseTenant") },
                ...tenants.map((x) => ({ value: x.id, label: ar ? x.nameAr : x.name })),
              ]}
            />
          </label>
        </div>

        <Note tone="neutral">{t("search.constrainedHint")}</Note>

        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3.5">
          <Button type="submit" variant="primary">
            {t("search.ask")}
          </Button>
          <Link
            href={closeHref}
            className="px-1 text-body font-medium text-ink-3 hover:text-ink hover:underline"
          >
            {t("common.cancel")}
          </Link>
        </div>
      </form>
    </Panel>
  );
}

/**
 * What the assistant made of the question.
 *
 * The interpretation and the emitted filter are both shown. "What did it
 * think I meant" is the question an operator has about any answer whose
 * filter they did not write themselves, and an answer that cannot be checked
 * is one that has to be trusted.
 */
export function SearchAnswerCard({
  interpretation,
  filter,
  count,
  t,
  locale,
}: {
  interpretation: string;
  filter: Record<string, unknown>;
  count: number;
  t: T;
  locale: Locale;
}) {
  const entries = Object.entries(filter).filter(
    ([, value]) =>
      value !== null && value !== undefined && value !== "" && value !== false,
  );

  return (
    <Card className="border-accent-border">
      <CardBody className="flex flex-col gap-3 px-5 py-4">
        <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="label">{t("search.interpretation")}</span>
          <span className="text-ui text-ink">{interpretation || t("search.noInterpretation")}</span>
        </span>

        <div className="flex flex-col gap-1.5">
          {/* The contract, shown. Only recognised keys are honoured and
              anything else the model emits is discarded server-side; this is
              what survived that. */}
          <span className="label">{t("search.filter")}</span>
          {entries.length ? (
            <ul className="flex flex-wrap gap-1.5">
              {entries.map(([key, value]) => (
                <li key={key}>
                  <Tag mono>{`${key}: ${Array.isArray(value) ? value.join(", ") : String(value)}`}</Tag>
                </li>
              ))}
            </ul>
          ) : (
            <span className="text-body text-ink-3">{t("search.noFilter")}</span>
          )}
        </div>

        <span className="flex items-center gap-1.5 text-body text-ink-2">
          <Num className="font-medium text-ink">{fmtNum(count, locale)}</Num>
          {t("search.matched")}
        </span>
      </CardBody>
    </Card>
  );
}
