import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import {
  can,
  exportDownloadHref,
  listExportJobs,
  listSuppressions,
  listTenantQueues,
  listTenants,
} from "@/lib/data";
import { workerView } from "@/lib/data";
import {
  fmtDate,
  fmtDateTime,
  fmtNum,
  fmtPct,
  fmtTime,
  INK_HEX,
  lri,
  relative,
  sevHex,
} from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  Meter,
  Note,
  Num,
  SectionHead,
  StatTile,
  StatusPill,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { Sparkline } from "@/components/domain/charts";
import { ActionLink } from "@/components/domain/formShell";
import { LiftSuppressionPanel } from "@/components/domain/assetForms";
import { errorMessage } from "@/lib/formResult";
import { IconDownload, IconRetry } from "@/components/chrome/icons";

/* Collection operations (FR-SCH-02…08, FR-FDB-03/04, FR-AST-04).
 *
 * This is the "is it actually running?" screen, and it is deliberately
 * distinct from system health: health is a status snapshot of sources and
 * workers, this is the *work* — whose scan is queued, what cadence resolved
 * to and from where, what is in backoff, and which exports are in flight.
 *
 * Three claims are made checkable here rather than stated in prose:
 *
 *   · Fair scheduling. Worker share is shown per tenant, so "one tenant's
 *     large scan cannot starve another's" is a number instead of a promise.
 *   · Cadence resolution. Every tenant shows the effective cadence *and*
 *     which of the four resolution levels produced it, because "hourly" is
 *     not useful on its own when the question is why a package minimum is
 *     being overridden.
 *   · Deferral, not loss. A tenant in backoff shows when it retries. Work
 *     is deferred and never dropped — if it were dropped, this screen would
 *     be the only place that could tell you, so it says so.
 */

const JOB_TONE = {
  queued: "idle",
  running: "info",
  ready: "ok",
  expired: "idle",
  failed: "bad",
} as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function OperationsPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* Which panel is open, on which suppression, and the refusal from the last
     attempt at it. `id` is needed as well as `act` because the table has
     many rows and each can hold an open panel. */
  searchParams: Promise<{
    act?: string;
    id?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const query = await searchParams;
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('operations.view')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("operations.view"))) {
    return <NotPermitted capability="operations.view" locale={locale} t={t} />;
  }

  const workers = await workerView();
  const ar = locale === "ar";

  const queues = await listTenantQueues();
  const tenants = await listTenants();
  const jobs = await listExportJobs();
  const suppressions = await listSuppressions();

  const totalQueued = queues.reduce((s, q) => s + q.queued, 0);
  const totalRunning = queues.reduce((s, q) => s + q.running, 0);
  const inBackoff = queues.filter((q) => q.backoffUntil).length;
  const activeExports = jobs.filter((j) => j.status === "queued" || j.status === "running").length;

  const tenantOf = (id: string) => tenants.find((x) => x.id === id)!;

  /* Lifting a suppression is case work, not operations: it puts a subject
     back in front of an analyst. `operations.view` is held by every operator
     role including operator_admin, who holds no `case.work` — so this screen
     is readable by somebody who may not press this particular control, and
     where that is so the row says why in words rather than greying out
     silently. The endpoint re-checks regardless (FR-RBAC-02). */
  const canLift = await can("case.work");

  const base = `/${locale}/console/operations`;
  const error = errorMessage(locale, query, t("actions.failed"));
  const openSuppression =
    query.act === "lift" ? suppressions.find((s) => s.id === query.id) : undefined;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("operations.title")}
        caption={t("operations.subtitle")}
        trailing={
          <Button size="sm" variant="subtle">
            <IconRetry className="size-4" />
            {t("operations.runNow")}
          </Button>
        }
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile
            caption={t("operations.queued")}
            value={fmtNum(totalQueued, locale)}
            hint={`${fmtNum(totalRunning, locale)} ${t("operations.running").toLowerCase()}`}
          />
          <StatTile
            caption={t("health.workers")}
            value={`${fmtNum(workers.classes.reduce((s, w) => s + w.up, 0), locale)}/${fmtNum(workers.classes.reduce((s, w) => s + w.total, 0), locale)}`}
            tone="ok"
          />
          <StatTile
            caption={t("operations.backoff")}
            value={fmtNum(inBackoff, locale)}
            hint={inBackoff ? t("operations.backoffHint").split(".")[0] : undefined}
            tone={inBackoff ? "crit" : "ink"}
          />
          <StatTile
            caption={t("operations.exports")}
            value={fmtNum(activeExports, locale)}
            hint={`${fmtNum(jobs.filter((j) => j.status === "ready").length, locale)} ${t("operations.jobStates.ready").toLowerCase()}`}
          />
        </CardBody>
      </Card>

      {/* ── Per-tenant queues ─────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("operations.queues")} caption={t("operations.queuesHint")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="980px">
            <thead>
              <tr>
                <TH>{t("cases.tenant")}</TH>
                <TH width="188px">{t("operations.effectiveCadence")}</TH>
                <TH width="150px">{t("operations.share")}</TH>
                <TH width="92px" align="end">
                  {t("operations.queued")}
                </TH>
                <TH width="92px" align="end" className="hidden md:table-cell">
                  {t("operations.running")}
                </TH>
                <TH width="138px" className="hidden lg:table-cell">
                  {t("operations.lastRun")}
                </TH>
                <TH width="150px">{t("operations.nextRun")}</TH>
                <TH width="104px" align="end" />
              </tr>
            </thead>
            <tbody>
              {queues.map((q) => {
                const tenant = tenantOf(q.tenantId);
                return (
                  <TR key={q.tenantId}>
                    <TD>
                      <span className="flex items-center gap-2">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-ui text-ink">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="text-body font-medium text-ink">
                          {t(`admin.${q.effectiveCadence}`)}
                        </span>
                        {/* Which of the four levels produced it. Without
                            this the cadence is a value with no provenance. */}
                        <span className="truncate text-meta text-ink-3">
                          {t("operations.resolvedFrom")}:{" "}
                          {t(`operations.cadenceSources.${q.cadenceSource}`)}
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex flex-col gap-1">
                        <Num className="text-body text-ink-2">{fmtPct(q.sharePct, locale)}</Num>
                        <Meter value={q.sharePct} max={1} tone="accent" label={t("operations.share")} />
                      </span>
                    </TD>
                    <TD align="end">
                      <Num className="text-body font-medium text-ink">
                        {fmtNum(q.queued, locale)}
                      </Num>
                    </TD>
                    <TD align="end" className="hidden md:table-cell">
                      <Num className="text-body text-ink-2">{fmtNum(q.running, locale)}</Num>
                    </TD>
                    <TD className="hidden lg:table-cell">
                      <span className="text-meta text-ink-3">{relative(q.lastRunAt, t)}</span>
                    </TD>
                    <TD>
                      {q.backoffUntil ? (
                        /* In backoff: the retry time is the useful fact, not
                           the scheduled next run, which will not happen
                           first. */
                        <span className="flex min-w-0 flex-col gap-0.5">
                          <StatusPill tone="warn" label={t("operations.backoff")} />
                          <span className="text-meta text-ink-3">
                            {t("operations.backoffUntil")}{" "}
                            <DateText>{fmtTime(q.backoffUntil, locale)}</DateText>
                          </span>
                          <Num className="text-meta text-crit-ink">
                            {t("operations.consecutiveFailures")}:{" "}
                            {fmtNum(q.consecutiveFailures, locale)}/3
                          </Num>
                        </span>
                      ) : (
                        <DateText className="text-meta text-ink-2">
                          {fmtDateTime(q.nextRunAt, locale)}
                        </DateText>
                      )}
                    </TD>
                    <TD align="end">
                      <Button size="sm" variant="quiet" title={lri(t("operations.runNowHint"))}>
                        {t("operations.runNow")}
                      </Button>
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="flex flex-col gap-3 border-t border-border-subtle px-5 py-4">
          <div className="flex flex-col gap-1">
            <span className="label">{t("operations.resolutionOrder")}</span>
            <p className="max-w-[88ch] text-body leading-relaxed text-ink-2">
              {t("operations.resolutionOrderHint")}
            </p>
          </div>
          <Note tone="warn">{t("operations.backoffHint")}</Note>
        </CardBody>
      </Card>

      {/* ── Worker pools ──────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,420px)_1fr]">
        <Card>
          <CardHead title={t("health.workers")} dense />
          <CardBody className="px-4 py-2">
            <ul className="flex flex-col">
              {workers.classes.map((w) => (
                <li
                  key={w.id}
                  className="flex items-center gap-3 border-b border-border-subtle py-2.5 last:border-0"
                >
                  <span className="min-w-0 flex-1 truncate text-body text-ink">
                    {ar ? w.labelAr : w.label}
                  </span>
                  <Sparkline
                    values={w.id === "capture" ? [2, 4, 7, 11, 14, 12, 14] : [1, 0, 2, 1, 3, 1, w.queue]}
                    tone={w.queue > 10 ? sevHex.critical : INK_HEX.accent}
                  />
                  <Num className="shrink-0 text-body text-ink-2">
                    {fmtNum(w.up, locale)}/{fmtNum(w.total, locale)}
                  </Num>
                  <Num
                    className={cn(
                      "shrink-0 basis-[52px] text-end text-body",
                      w.queue > 10 ? "font-medium text-crit-ink" : "text-ink-3",
                    )}
                  >
                    {fmtNum(w.queue, locale)}
                  </Num>
                </li>
              ))}
            </ul>
            <p className="label border-t border-border pt-2">{t("health.queueDepth")}</p>
          </CardBody>
        </Card>

        {/* ── Export jobs ────────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("operations.exports")} caption={t("operations.exportsHint")} dense />
          <CardBody pad={false} className="px-2 py-2">
            <TableWrap minWidth="720px">
              <thead>
                <tr>
                  <TH width="104px">{t("cases.reference")}</TH>
                  <TH width="120px">{t("cases.tenant")}</TH>
                  <TH>{t("operations.requestedBy")}</TH>
                  <TH width="92px" align="end" className="hidden md:table-cell">
                    {t("operations.rows")}
                  </TH>
                  <TH width="168px">{t("common.status")}</TH>
                  <TH width="92px" align="end" />
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => {
                  const tenant = tenantOf(j.tenantId);
                  return (
                    <TR key={j.id}>
                      <TD>
                        <span className="ident text-meta text-ink-2">{j.id}</span>
                      </TD>
                      <TD>
                        <span className="flex items-center gap-1.5">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
                        </span>
                      </TD>
                      <TD>
                        <span className="flex min-w-0 flex-col gap-0.5">
                          <span className="truncate text-body text-ink">{j.requestedBy}</span>
                          <span className="flex flex-wrap items-center gap-1.5 text-meta text-ink-3">
                            <Tag mono>{j.format}</Tag>
                            {t(`findings.export${j.kind === "detailed" ? "Detailed" : "Summary"}`).split(" (")[0]}
                            <span aria-hidden>·</span>
                            {relative(j.requestedAt, t)}
                          </span>
                        </span>
                      </TD>
                      <TD align="end" className="hidden md:table-cell">
                        <Num className="text-body text-ink-2">
                          {j.rows == null ? "—" : fmtNum(j.rows, locale)}
                        </Num>
                      </TD>
                      <TD>
                        <span className="flex min-w-0 flex-col gap-1">
                          <StatusPill
                            tone={JOB_TONE[j.status]}
                            label={t(`operations.jobStates.${j.status}`)}
                          />
                          {j.status === "running" ? (
                            /* `progress` is 0-100; Meter's default max is 1,
                               so without this any value at all drew a full
                               bar. */
                            <Meter
                              value={j.progress}
                              max={100}
                              tone="accent"
                              label={t("reports.progress")}
                            />
                          ) : null}
                          {/* A time-limited link that has lapsed says so.
                              An export whose link silently stopped working
                              is a support ticket. */}
                          {/* No retry control: an export is re-*requested*
                              from the findings screen with its filters, and
                              there is no endpoint that repeats this job. The
                              reason it failed is the useful thing, and it
                              says whether asking again would help. */}
                          {j.error ? (
                            <span className="text-meta leading-snug text-crit-ink">
                              {j.error}
                            </span>
                          ) : null}
                          {j.expiresAt ? (
                            <span
                              className={cn(
                                "text-meta",
                                j.status === "expired" ? "text-med-ink" : "text-ink-3",
                              )}
                            >
                              {j.status === "expired"
                                ? t("operations.linkExpired")
                                : t("operations.linkExpires")}{" "}
                              <DateText>{fmtDateTime(j.expiresAt, locale)}</DateText>
                            </span>
                          ) : null}
                        </span>
                      </TD>
                      <TD align="end">
                        {/* `downloadable` is the server's answer, not
                            `status === "ready"`: the link expires against
                            the server's clock and a row read a minute ago
                            may already have lapsed. A link rather than a
                            button, because the response is a file. */}
                        {j.downloadable ? (
                          <a
                            href={exportDownloadHref(j.id)}
                            download
                            title={lri(t("common.download"))}
                            className="tap press t-fast inline-flex size-7 items-center justify-center rounded-sm border border-border bg-surface text-ink shadow-xs hover:border-border-strong hover:bg-sunken"
                          >
                            <IconDownload className="size-4" />
                            <span className="sr-only">{t("common.download")}</span>
                          </a>
                        ) : (
                          <span className="text-meta text-muted">—</span>
                        )}
                      </TD>
                    </TR>
                  );
                })}
              </tbody>
            </TableWrap>
          </CardBody>
        </Card>
      </div>

      {/* ── Suppressions (FR-AST-04) ─────────────────────────────────── */}
      {openSuppression ? (
        <LiftSuppressionPanel
          suppression={openSuppression}
          t={t}
          locale={locale}
          back={base}
          closeHref={base}
          error={query.id === openSuppression.id ? error : undefined}
        />
      ) : null}
      {error && !openSuppression ? <Note tone="bad">{error}</Note> : null}
      <Card>
        <CardHead
          title={t("operations.suppressions")}
          caption={t("operations.suppressionsHint")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1024px">
            <thead>
              <tr>
                <TH width="200px">{t("cases.identifier")}</TH>
                <TH width="118px">{t("cases.tenant")}</TH>
                <TH>{t("admin.reason")}</TH>
                <TH width="148px" className="hidden lg:table-cell">
                  {t("operations.suppressedBy")}
                </TH>
                <TH width="130px">{t("operations.lifts")}</TH>
                <TH width="104px" align="end">
                  {""}
                </TH>
              </tr>
            </thead>
            <tbody>
              {suppressions.map((sp) => {
                const tenant = tenantOf(sp.tenantId);
                return (
                  <TR key={sp.id}>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        {/* Never a link. The suppressed value is still an
                            abusive host in some cases, and this screen
                            follows the same rule as the evidence panel. */}
                        <span className="ident truncate text-body font-medium text-ink">
                          {sp.value}
                        </span>
                        <span className="ident text-meta text-ink-3">{sp.caseRef}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-1">
                        <span className="text-body leading-relaxed text-ink-2">
                          {ar ? sp.reasonAr : sp.reason}
                        </span>
                        {sp.reRaiseOnChange ? (
                          <Tag tone="accent">{t("operations.reRaiseOnChange")}</Tag>
                        ) : null}
                      </span>
                    </TD>
                    <TD className="hidden lg:table-cell">
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="truncate text-body text-ink-2">{sp.suppressedBy}</span>
                        <DateText className="text-meta text-ink-3">
                          {fmtDate(sp.suppressedAt, locale)}
                        </DateText>
                      </span>
                    </TD>
                    <TD>
                      <DateText className="text-body text-ink-2">
                        {fmtDate(sp.expiresAt, locale)}
                      </DateText>
                    </TD>
                    <TD align="end">
                      {/* Three states, three different things to say. An
                          entry already lifted is history and offers nothing;
                          an operator_admin can read this table but does not
                          hold case work, so they are told that rather than
                          shown a control that would refuse them. */}
                      {!sp.active ? (
                        <Tag tone="neutral">{t("assets.lifted")}</Tag>
                      ) : canLift ? (
                        <ActionLink href={`${base}?act=lift&id=${encodeURIComponent(sp.id)}`}>
                          {t("assets.liftAction")}
                        </ActionLink>
                      ) : (
                        <span className="text-micro text-ink-3">
                          {t("actions.needsCapability", { capability: "case.work" })}
                        </span>
                      )}
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>
    </div>
  );
}
