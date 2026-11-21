import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listScanRuns, listTenants } from "@/lib/data";
import {
  BACKUP_STATUS,
  LLM_STATUS,
  MAILBOXES,
  RATE_LIMITS,
  SOURCE_HEALTH,
  WORKERS,
} from "@/lib/mock/ops";
import { fmtDateTime, fmtDuration, fmtMoney, fmtNum, fmtPct, fmtTime, INK_HEX, lri, sevHex } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  DataRow,
  Meter,
  Note,
  Num,
  SectionHead,
  StatTile,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";
import { Sparkline } from "@/components/domain/charts";

/* Operational health (FR-ADM-08).
 *
 * This screen exists because every failure mode in this product is silent:
 * a stalled CT poller, an exhausted rate limit, a capture backlog or a dead
 * mail connector all look like "no new findings". Each is surfaced with the
 * number that proves it, not just a green tick. */

const STATUS_TONE = {
  available: { dot: "bg-ok", text: "text-ok", key: "available" },
  degraded: { dot: "bg-med", text: "text-med-ink", key: "degraded" },
  unavailable: { dot: "bg-crit", text: "text-crit-ink", key: "unavailable" },
} as const;

function StatusPill({
  status,
  label,
}: {
  status: keyof typeof STATUS_TONE;
  label: string;
}) {
  const tone = STATUS_TONE[status];
  return (
    <span className={cn("flex shrink-0 items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wide", tone.text)}>
      <span aria-hidden className={cn("inline-block size-1.5 rounded-full", tone.dot)} />
      {label}
    </span>
  );
}

export default async function HealthPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const runs = listScanRuns();
  const tenants = listTenants();
  const captureQueue = WORKERS.find((w) => w.id === "capture")!;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("health.title")} caption={t("health.subtitle")} />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-4">
          <StatTile
            caption={t("health.queueDepth")}
            value={fmtNum(WORKERS.reduce((s, w) => s + w.queue, 0), locale)}
            hint={`${t("health.captureConcurrency")}: ${lri(`${captureQueue.up}/${captureQueue.total}`)}`}
            tone={captureQueue.queue > 10 ? "crit" : "ink"}
          />
          <StatTile
            caption={t("health.workers")}
            value={`${fmtNum(WORKERS.reduce((s, w) => s + w.up, 0), locale)}/${fmtNum(WORKERS.reduce((s, w) => s + w.total, 0), locale)}`}
            tone="ok"
          />
          <StatTile
            caption={t("health.llmSpend")}
            value={fmtMoney(LLM_STATUS.spendUsd, locale)}
            hint={`${lri(fmtPct(LLM_STATUS.spendUsd / LLM_STATUS.budgetUsd, locale))} ${t("common.of")} ${lri(fmtMoney(LLM_STATUS.budgetUsd, locale))}`}
          />
          <StatTile
            caption={t("health.lastBackup")}
            value={fmtTime(BACKUP_STATUS.lastBackupAt, locale)}
            hint={lri(`RPO ${BACKUP_STATUS.rpoHours}h · RTO ${BACKUP_STATUS.rtoHours}h`)}
            tone="ok"
          />
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* Collection sources. */}
        <Card>
          <CardHead title={t("dashboard.scanHealth")} dense />
          <CardBody className="px-4 py-2">
            <ul className="flex flex-col">
              {SOURCE_HEALTH.map((s) => (
                <li
                  key={s.id}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line py-2.5 last:border-0"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12.5px] font-medium text-ink">
                      {locale === "ar" ? s.labelAr : s.label}
                    </span>
                    <span className="block truncate text-[11.5px] text-ink-3">
                      {locale === "ar" ? s.detailAr : s.detail}
                    </span>
                  </span>
                  <StatusPill status={s.status} label={t(`health.${s.status}`)} />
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
              {WORKERS.map((w) => (
                <li
                  key={w.id}
                  className="flex items-center gap-3 border-b border-line py-2.5 last:border-0"
                >
                  <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink">
                    {locale === "ar" ? w.labelAr : w.label}
                  </span>
                  <Sparkline
                    values={
                      w.id === "capture"
                        ? [2, 4, 7, 11, 14, 12, 14]
                        : [1, 0, 2, 1, 3, 1, w.queue]
                    }
                    tone={w.queue > 10 ? sevHex.critical : INK_HEX.accent}
                  />
                  <span className="num shrink-0 text-[12px] text-ink-2">
                    {fmtNum(w.up, locale)}/{fmtNum(w.total, locale)}
                  </span>
                  <span
                    className={cn(
                      "num shrink-0 basis-[52px] text-end text-[12px]",
                      w.queue > 10 ? "font-medium text-crit-ink" : "text-ink-3",
                    )}
                  >
                    {fmtNum(w.queue, locale)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="label border-t border-line pt-2">{t("health.queueDepth")}</p>
          </CardBody>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,360px)]">
        {/* Rate limits. Exceeding a limit defers work; it never drops it. */}
        <Card>
          <CardHead title={t("health.rateLimits")} dense />
          <CardBody className="px-5 py-4">
            <ul className="flex flex-col gap-3.5">
              {RATE_LIMITS.map((r) => {
                const pct = r.used / r.limit;
                return (
                  <li key={r.id} className="flex flex-col gap-1.5">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                      <span className="text-[12.5px] font-medium text-ink">
                        {locale === "ar" ? r.labelAr : r.label}
                      </span>
                      <span className="flex items-center gap-1.5 text-[11.5px] text-ink-2">
                        <Num>
                          {fmtNum(r.used, locale)} / {fmtNum(r.limit, locale)}
                        </Num>
                        <span className="text-ink-3">
                          (<Num>{fmtPct(pct, locale)}</Num> {t("health.used")})
                        </span>
                      </span>
                    </div>
                    <Meter
                      value={r.used}
                      max={r.limit}
                      tone={pct > 0.85 ? "crit" : pct > 0.6 ? "med" : "accent"}
                    />
                    <span className="text-[11px] text-ink-3">
                      {t("health.resets")}{" "}
                      <Num>{fmtDateTime(r.resetsAt, locale)}</Num>
                    </span>
                  </li>
                );
              })}
            </ul>
          </CardBody>
        </Card>

        <div className="flex flex-col gap-5">
          {/* Model gateway. Spend and rejection rate matter as much as uptime. */}
          <Card>
            <CardHead
              title={t("health.llm")}
              trailing={<StatusPill status={LLM_STATUS.status} label={t("health.available")} />}
              dense
            />
            <CardBody className="px-4 py-1">
              <dl className="flex flex-col">
                <DataRow label={t("caseDetail.model")} mono>{LLM_STATUS.model}</DataRow>
                <DataRow label={t("health.llmSpend")}>
                  <span className="num">{fmtMoney(LLM_STATUS.spendUsd, locale)}</span>
                </DataRow>
                <DataRow label={t("caseDetail.agents")}>
                  <span className="num">{fmtNum(LLM_STATUS.invocations, locale)}</span>
                </DataRow>
                <DataRow label={t("caseDetail.rejectProposal")}>
                  <span className="num">{fmtPct(LLM_STATUS.rejectionRate, locale, 1)}</span>
                </DataRow>
                <DataRow label={t("caseDetail.latency")}>
                  <span className="num">
                    {fmtNum(LLM_STATUS.p95LatencyMs / 1000, locale, { maximumFractionDigits: 1 })}s
                  </span>
                </DataRow>
              </dl>
            </CardBody>
          </Card>

          <Card>
            <CardHead title={t("health.mailboxes")} dense />
            <CardBody className="px-4 py-2">
              <ul className="flex flex-col">
                {MAILBOXES.map((m) => (
                  <li
                    key={m.id}
                    className="flex items-center gap-2.5 border-b border-line py-2 last:border-0"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="ident block truncate text-[11.5px] font-medium text-ink">
                        {m.address}
                      </span>
                      <span className="block truncate text-[11px] text-ink-3">
                        {locale === "ar" ? m.purposeAr : m.purpose}
                      </span>
                    </span>
                    <StatusPill status={m.status} label={t("health.available")} />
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
        <CardHead title={t("health.scanRuns")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH width="92px">{t("cases.reference")}</TH>
                <TH width="128px">{t("cases.tenant")}</TH>
                <TH width="150px">{t("findings.source")}</TH>
                <TH width="104px">{t("health.trigger")}</TH>
                <TH width="138px">{t("common.today")}</TH>
                <TH width="88px" align="end">
                  {t("health.duration")}
                </TH>
                <TH width="78px" align="end">
                  {t("health.assetsChecked")}
                </TH>
                <TH width="88px" align="end">
                  {t("health.candidates")}
                </TH>
                <TH width="118px">{t("state.label")}</TH>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const tenant = tenants.find((x) => x.id === r.tenantId)!;
                return (
                  <tr key={r.id} className="row-hover">
                    <TD>
                      <span className="ident text-[11.5px] text-ink-2">{r.id}</span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-[12px] text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      <span className="truncate text-[12px] text-ink-2">
                        {t(`findings.sources.${r.source}`)}
                      </span>
                    </TD>
                    <TD>
                      <span className="text-[12px] text-ink-3">{t(`health.${r.trigger}`)}</span>
                    </TD>
                    <TD>
                      <span className="num text-[11.5px] text-ink-2">
                        {fmtDateTime(r.startedAt, locale)}
                      </span>
                    </TD>
                    <TD align="end">
                      <span className="num text-[12px] text-ink-2">
                        {fmtDuration(r.durationSec, locale)}
                      </span>
                    </TD>
                    <TD align="end">
                      <span className="num text-[12px] text-ink-2">
                        {fmtNum(r.assetsChecked, locale)}
                      </span>
                    </TD>
                    <TD align="end">
                      <span className="num text-[12px] font-medium text-ink">
                        {fmtNum(r.candidates, locale)}
                      </span>
                    </TD>
                    <TD>
                      <span
                        className={cn(
                          "flex items-center gap-1.5 text-[12px] font-medium",
                          r.status === "succeeded"
                            ? "text-ok"
                            : r.status === "running"
                              ? "text-accent"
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
                        {r.errors ? (
                          <span className="num text-[11px] text-crit-ink">
                            ({fmtNum(r.errors, locale)})
                          </span>
                        ) : null}
                      </span>
                    </TD>
                  </tr>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("health.backup")} dense />
          <CardBody className="px-4 py-1">
            <dl className="flex flex-col">
              <DataRow label={t("health.lastBackup")}>
                {fmtDateTime(BACKUP_STATUS.lastBackupAt, locale)}
              </DataRow>
              <DataRow label={t("health.lastRestoreTest")}>
                {fmtDateTime(BACKUP_STATUS.lastRestoreTestAt, locale)}
              </DataRow>
              <DataRow label={t("health.rpo")}>
                <span className="num">{BACKUP_STATUS.rpoHours}h</span>
              </DataRow>
              <DataRow label={t("health.rto")}>
                <span className="num">~{BACKUP_STATUS.rtoHours}h</span>
              </DataRow>
              <DataRow label={t("common.total")}>
                <span className="num">{fmtNum(BACKUP_STATUS.sizeGb, locale)} GB</span>
              </DataRow>
            </dl>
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
