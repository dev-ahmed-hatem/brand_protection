import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import {
  can,
  agentMetrics,
  backupPosture,
  listIntegrations,
  listMailboxes,
  listScanRuns,
  listTenants,
  workerView,
} from "@/lib/data";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  toggleInList,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import type { ScanRun } from "@/lib/types";
import { fmtDateTime, fmtDuration, fmtMoney, fmtNum, fmtPct, fmtTime, lri } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DataRow,
  DateText,
  FilterChip,
  Meter,
  Note,
  Num,
  SectionHead,
  StatTile,
  StatusPill,
  type StatusTone,
  TenantMark,
} from "@/components/ui/primitives";

/* Operational health (FR-ADM-08).
 *
 * This screen exists because every failure mode in this product is silent:
 * a stalled CT poller, an exhausted rate limit, a capture backlog or a dead
 * mail connector all look like "no new findings". Each is surfaced with the
 * number that proves it, not just a green tick. */

/* Status tone per source state. The pill itself is shared
 * (`ui/primitives`), so this screen and the integrations screen cannot
 * drift apart on what "degraded" looks like. */
const SOURCE_TONE: Record<string, StatusTone> = {
  available: "ok",
  degraded: "warn",
  unavailable: "bad",
  not_configured: "idle",
};

/* Status words come from the server's own vocabulary, and `not_configured`
   is one of them — FR-API-07 counts "never set up" separately from "down",
   because the operator action is different. */
const STATUS_KEY: Record<string, string> = {
  available: "health.available",
  degraded: "health.degraded",
  unavailable: "health.unavailable",
  not_configured: "common.notConfigured",
};

export const instant = false;

export default async function HealthPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<RawParams>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const sp = await searchParams;
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('operations.view')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("operations.view"))) {
    return <NotPermitted capability="operations.view" locale={locale} t={t} />;
  }

  const base = `/${locale}/console/admin/health`;

  const [runs, tenants, workers, integrations, agents, mailboxes, backup] =
    await Promise.all([
      listScanRuns(),
      listTenants(),
      workerView(),
      listIntegrations(),
      agentMetrics(),
      listMailboxes(),
      backupPosture(),
    ]);

  /* The collection and enrichment connectors, which is what "scan health"
     means — the outbound and identity ones have their own screen. */
  const sources = integrations.items.filter((i) =>
    ["collection", "enrichment", "social"].includes(i.category),
  );
  /* Only the connectors that actually report a quota. While every slot is a
     mock, that is none of them — and the card says so rather than drawing
     meters for budgets nobody is spending. */
  const quotas = integrations.items.filter((i) => i.rateLimit !== null);
  const captureQueue = workers.classes.find((w) => w.id === "capture");
  const queueDepth = workers.classes.reduce((sum, w) => sum + w.queue, 0);
  const workersUp = workers.classes.reduce((sum, w) => sum + w.up, 0);
  const workersTotal = workers.classes.reduce((sum, w) => sum + w.total, 0);

  const state = readTableState(sp, { defaultSort: "started", listKeys: ["st"] });
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const filteredRuns = runs.filter(
    (r) => !state.lists.st.length || state.lists.st.includes(r.status),
  );
  const sortedRuns = sortRows(filteredRuns, state, {
    id: (r) => r.id,
    tenant: (r) => r.tenantId,
    source: (r) => r.source,
    trigger: (r) => r.trigger,
    started: (r) => new Date(r.startedAt).getTime(),
    duration: (r) => r.durationSec,
    assets: (r) => r.assetsChecked,
    candidates: (r) => r.candidates,
    status: (r) => r.status,
  });
  const {
    rows: runRows,
    page: runPage,
    total: runTotal,
  } = paginate(sortedRuns, state);

  const runColumns: Array<Column<ScanRun>> = [
    {
      key: "id",
      label: t("cases.reference"),
      sortable: true,
      width: "104px",
      cell: (r) => <span className="ident text-meta text-ink-2">{r.id}</span>,
    },
    {
      key: "tenant",
      label: t("cases.tenant"),
      sortable: true,
      width: "134px",
      cell: (r) => {
        const tenant = tenants.find((x) => x.id === r.tenantId)!;
        return (
          <span className="flex items-center gap-1.5">
            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
            <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
          </span>
        );
      },
    },
    {
      key: "source",
      label: t("findings.source"),
      sortable: true,
      width: "158px",
      hideBelow: "lg",
      cell: (r) => (
        <span className="truncate text-body text-ink-2">
          {t(`findings.sources.${r.source}`)}
        </span>
      ),
    },
    {
      key: "trigger",
      label: t("health.trigger"),
      sortable: true,
      width: "110px",
      hideBelow: "md",
      cell: (r) => <span className="text-body text-ink-3">{t(`health.${r.trigger}`)}</span>,
    },
    {
      key: "started",
      label: t("common.today"),
      sortable: true,
      width: "148px",
      cell: (r) => <DateText className="text-meta text-ink-2">{fmtDateTime(r.startedAt, locale)}</DateText>,
    },
    {
      key: "duration",
      label: t("health.duration"),
      sortable: true,
      align: "end",
      width: "94px",
      hideBelow: "md",
      cell: (r) => <Num className="text-body text-ink-2">{fmtDuration(r.durationSec, locale)}</Num>,
    },
    {
      key: "assets",
      label: t("health.assetsChecked"),
      sortable: true,
      align: "end",
      width: "84px",
      hideBelow: "lg",
      cell: (r) => <Num className="text-body text-ink-2">{fmtNum(r.assetsChecked, locale)}</Num>,
    },
    {
      key: "candidates",
      label: t("health.candidates"),
      sortable: true,
      align: "end",
      width: "94px",
      cell: (r) => (
        <Num className="text-body font-medium text-ink">{fmtNum(r.candidates, locale)}</Num>
      ),
    },
    {
      key: "status",
      label: t("state.label"),
      sortable: true,
      width: "132px",
      cell: (r) => (
        <span
          className={cn(
            "flex items-center gap-1.5 text-body font-medium",
            r.status === "succeeded"
              ? "text-ok-ink"
              : r.status === "running"
                ? "text-accent-text"
                : r.status === "partial"
                  ? "text-med-ink"
                  : "text-crit-ink",
          )}
        >
          <span
            aria-hidden
            className={cn(
              "inline-block size-1.5 rounded-full",
              r.status === "succeeded"
                ? "bg-ok"
                : r.status === "running"
                  ? "bg-accent"
                  : r.status === "partial"
                    ? "bg-med"
                    : "bg-crit",
            )}
          />
          {t(`health.${r.status}`)}
          {r.errors ? <Num className="text-meta text-crit-ink">({fmtNum(r.errors, locale)})</Num> : null}
        </span>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("health.title")} caption={t("health.subtitle")} />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile
            caption={t("health.queueDepth")}
            value={fmtNum(queueDepth, locale)}
            hint={
              captureQueue
                ? `${t("health.captureConcurrency")}: ${lri(`${captureQueue.up}/${captureQueue.total}`)}`
                : undefined
            }
            tone={queueDepth > 10 ? "crit" : "ink"}
          />
          <StatTile
            caption={t("health.workers")}
            value={`${fmtNum(workersUp, locale)}/${fmtNum(workersTotal, locale)}`}
            hint={workers.broker.mode}
            tone={workers.broker.eager ? "ink" : "ok"}
          />
          <StatTile
            caption={t("health.llmSpend")}
            value={fmtMoney(agents.spentUsd, locale)}
            hint={
              agents.capUsd
                ? `${lri(fmtPct(agents.spentUsd / agents.capUsd, locale))} ${t("common.of")} ${lri(fmtMoney(agents.capUsd, locale))}`
                : undefined
            }
            tone={agents.paused ? "crit" : "ink"}
          />
          <StatTile
            caption={t("health.lastBackup")}
            value={
              backup.lastBackupAt
                ? fmtTime(backup.lastBackupAt, locale)
                : t("common.never")
            }
            hint={lri(`RPO ${backup.rpoHours}h · RTO ${backup.rtoHours}h`)}
            tone={backup.configured ? "ok" : "crit"}
          />
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Collection sources. */}
        <Card>
          <CardHead title={t("dashboard.scanHealth")} dense />
          <CardBody className="px-4 py-2">
            <ul className="flex flex-col">
              {sources.map((s) => (
                <li
                  key={s.id}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border py-2.5 last:border-0"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-body font-medium text-ink">
                      {locale === "ar" ? s.nameAr : s.name}
                    </span>
                    {/* The connector's own account of itself where it has
                        one, and what breaks when it is down otherwise. */}
                    <span className="block truncate text-meta text-ink-3">
                      {(locale === "ar" ? s.lastErrorAr : s.lastError) ??
                        (locale === "ar" ? s.dependencyAr : s.dependency)}
                    </span>
                  </span>
                  <StatusPill
                    tone={SOURCE_TONE[s.status] ?? "idle"}
                    label={t(STATUS_KEY[s.status] ?? "health.degraded")}
                  />
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>

        {/* Workers and queues. */}
        <Card>
          <CardHead title={t("health.workers")} dense />
          <CardBody className="px-4 py-2">
            <ul className="flex flex-col">
              {workers.classes.map((w) => (
                <li
                  key={w.id}
                  className="flex items-center gap-3 border-b border-border py-2.5 last:border-0"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-body text-ink">
                      {locale === "ar" ? w.labelAr : w.label}
                    </span>
                    <span className="block truncate text-meta text-ink-3">
                      {locale === "ar" ? w.purposeAr : w.purpose}
                    </span>
                  </span>
                  <span className="num shrink-0 text-body text-ink-2">
                    {fmtNum(w.up, locale)}/{fmtNum(w.total, locale)}
                  </span>
                  <span
                    className={cn(
                      "num shrink-0 basis-[52px] text-end text-body",
                      w.queue > 10 ? "font-medium text-crit-ink" : "text-ink-3",
                    )}
                  >
                    {fmtNum(w.queue, locale)}
                  </span>
                </li>
              ))}
            </ul>
            {/* How work is actually executed. In development Celery runs
                inline, and a screen implying six separate workers when there
                is one process would be describing a deployment that does not
                exist. */}
            <p className="border-t border-border pt-2 text-meta text-ink-3">
              {locale === "ar" ? workers.broker.noteAr : workers.broker.note}
            </p>
          </CardBody>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,360px)]">
        {/* Rate limits. Exceeding a limit defers work; it never drops it. */}
        <Card>
          <CardHead title={t("health.rateLimits")} dense />
          <CardBody className="px-5 py-4">
            <ul className="flex flex-col gap-3.5">
              {quotas.map((r) => {
                const pct = r.rateLimit!.used / r.rateLimit!.limit;
                return (
                  <li key={r.id} className="flex flex-col gap-1.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                      <span className="text-body font-medium text-ink">
                        {locale === "ar" ? r.nameAr : r.name}
                      </span>
                      <span className="flex items-center gap-1.5 text-meta text-ink-2">
                        <Num>
                          {fmtNum(r.rateLimit!.used, locale)} /{" "}
                          {fmtNum(r.rateLimit!.limit, locale)}
                        </Num>
                        <span className="text-ink-3">
                          (<Num>{fmtPct(pct, locale)}</Num> {t("health.used")})
                        </span>
                      </span>
                    </div>
                    <Meter
                      value={r.rateLimit!.used}
                      max={r.rateLimit!.limit}
                      tone={pct > 0.85 ? "crit" : pct > 0.6 ? "med" : "accent"}
                    />
                    <span className="text-meta text-ink-3">
                      {t("health.resets")}{" "}
                      <DateText>{fmtDateTime(r.rateLimit!.resetsAt, locale)}</DateText>
                    </span>
                  </li>
                );
              })}
            </ul>
            {/* No connector reports a quota while every slot is pointed at
                its mock. An empty card reads as a loading failure, so the
                reason is stated. */}
            {quotas.length === 0 ? (
              <p className="text-ui text-ink-3">
                {locale === "ar"
                  ? "لا يُبلِّغ أي موصّل عن حصة استخدام: جميع المنافذ الأربعة تعمل ببيانات اصطناعية، ولا توجد حدود معدّل خارجية تُستهلك."
                  : "No connector reports a quota: all four slots are running on synthetic data, so there is no upstream rate limit being consumed."}
              </p>
            ) : null}
          </CardBody>
        </Card>

        <div className="flex flex-col gap-5">
          {/* Model gateway. Spend and rejection rate matter as much as uptime. */}
          <Card>
            <CardHead
              title={t("health.llm")}
              trailing={
                <StatusPill
                  tone={SOURCE_TONE[agents.gateway.status] ?? "idle"}
                  label={t(STATUS_KEY[agents.gateway.status] ?? "health.degraded")}
                />
              }
              dense
            />
            <CardBody className="px-4 py-1">
              <dl className="flex flex-col">
                <DataRow label={t("caseDetail.model")} mono>
                  {agents.gateway.model || agents.gateway.provider}
                </DataRow>
                <DataRow label={t("health.llmSpend")}>
                  <span className="num">{fmtMoney(agents.spentUsd, locale)}</span>
                </DataRow>
                <DataRow label={t("caseDetail.agents")}>
                  <span className="num">{fmtNum(agents.invocations, locale)}</span>
                </DataRow>
                <DataRow label={t("caseDetail.rejectProposal")}>
                  <span className="num">
                    {agents.rejectionRate === null
                      ? t("common.none")
                      : fmtPct(agents.rejectionRate, locale, 1)}
                  </span>
                </DataRow>
                <DataRow label={t("caseDetail.latency")}>
                  <span className="num">
                    {fmtNum(agents.gateway.p95LatencyMs / 1000, locale, {
                      maximumFractionDigits: 1,
                    })}
                    s
                  </span>
                </DataRow>
              </dl>
              {/* The flag that stops a green pill implying a live gateway. */}
              {agents.gateway.synthetic ? (
                <p className="border-t border-border py-2 text-meta text-ink-3">
                  {locale === "ar" ? agents.gateway.detailAr : agents.gateway.detail}
                </p>
              ) : null}
            </CardBody>
          </Card>

          <Card>
            <CardHead title={t("health.mailboxes")} dense />
            <CardBody className="px-4 py-2">
              <ul className="flex flex-col">
                {mailboxes.map((m) => (
                  <li
                    key={m.id}
                    className="flex items-center gap-2.5 border-b border-border py-2 last:border-0"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="ident block truncate text-meta font-medium text-ink">
                        {m.address}
                      </span>
                      {/* Sending-domain alignment, not just reachability: mail
                          that fails DMARC is delivered nowhere useful while the
                          mailbox itself looks perfectly healthy. */}
                      <span className="block truncate text-meta text-ink-3">
                        {m.purpose} ·{" "}
                        {lri(`SPF ${m.spf} · DKIM ${m.dkim} · DMARC ${m.dmarc}`)}
                      </span>
                    </span>
                    <StatusPill
                      tone={
                        !m.isActive
                          ? "idle"
                          : m.spf === "pass" && m.dkim === "pass"
                            ? "ok"
                            : "warn"
                      }
                      label={t(
                        !m.isActive
                          ? "common.disabled"
                          : m.spf === "pass" && m.dkim === "pass"
                            ? "health.available"
                            : "health.degraded",
                      )}
                    />
                  </li>
                ))}
              </ul>
            </CardBody>
          </Card>
        </div>
      </div>

      {/* Scan runs. The record an operator checks when a tenant asks why a
          domain was not caught sooner. */}
      <Card>
        <CardHead
          title={t("health.scanRuns")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {(["succeeded", "partial", "failed", "running"] as const).map((st) => (
                <FilterChip
                  key={st}
                  href={href({ st: toggleInList(state.lists.st, st), page: null })}
                  active={state.lists.st.includes(st)}
                >
                  {t(`health.${st}`)}
                </FilterChip>
              ))}
            </div>
          }
        />
        <DataTable
          rows={runRows}
          columns={runColumns}
          state={state}
          page={runPage}
          total={runTotal}
          href={href}
          labels={tableLabels(t)}
          rowKey={(r) => r.id}
          minWidth="1080px"
        />
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("health.backup")} dense />
          <CardBody className="px-4 py-1">
            <dl className="flex flex-col">
              <DataRow label={t("health.lastBackup")}>
                {backup.lastBackupAt ? (
                  <DateText>{fmtDateTime(backup.lastBackupAt, locale)}</DateText>
                ) : (
                  <span className="text-crit-ink">{t("common.never")}</span>
                )}
              </DataRow>
              <DataRow label={t("health.lastRestoreTest")}>
                {backup.lastRestoreTestAt ? (
                  <DateText>{fmtDateTime(backup.lastRestoreTestAt, locale)}</DateText>
                ) : (
                  <span className="text-crit-ink">{t("common.never")}</span>
                )}
              </DataRow>
              <DataRow label={t("health.rpo")}>
                <span className="num">{lri(`${backup.rpoHours}h`)}</span>
              </DataRow>
              <DataRow label={t("health.rto")}>
                <span className="num">{lri(`~${backup.rtoHours}h`)}</span>
              </DataRow>
              <DataRow label={t("common.total")}>
                <span className="num">
                  {backup.sizeBytes === null
                    ? t("common.none")
                    : lri(
                        `${fmtNum(backup.sizeBytes / 1_048_576, locale, {
                          maximumFractionDigits: 1,
                        })} MB`,
                      )}{" "}
                  <span className="text-ink-3">({backup.engine})</span>
                </span>
              </DataRow>
            </dl>
            {/* The objectives are commitments, read from configuration. The
                timestamps are observations, and nothing in this deployment
                takes backups — stating that is the point of the card. */}
            <p className="border-t border-border py-2 text-meta text-ink-3">
              {locale === "ar" ? backup.noteAr : backup.note}
            </p>
          </CardBody>
        </Card>

        <div className="flex flex-col gap-4">
          <Note tone="warn">{t("health.fallbackNote")}</Note>
          <Note tone="neutral">
            {locale === "ar"
              ? "تجاوز حد المعدّل يؤجّل العمل ولا يُسقطه أبداً. وتُعاد محاولة الفحص الفاشل بتراجع أسّي ويُرفع تنبيه تشغيلي بعد ثلاث حالات فشل متتالية."
              : "Exceeding a rate limit defers work; it never drops it. A failed scan retries with exponential backoff and raises an operational alert after three consecutive failures."}
          </Note>
        </div>
      </div>
    </div>
  );
}
