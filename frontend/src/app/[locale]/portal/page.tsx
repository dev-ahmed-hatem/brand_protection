import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  currentPrincipal,
  detectionTrend,
  portalAssets,
  portalCases,
  portalDashboard,
  portalReports,
} from "@/lib/data";
import { age, fmtDate, fmtNum, fsi } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  Identifier,
  LinkButton,
  Note,
  SeverityChip,
  StateChip,
  TD,
  TH,
  TableWrap,
  cn,
} from "@/components/ui/primitives";
import { DetectionTrend, SeverityDistribution } from "@/components/domain/charts";
import {
  IconAlert,
  IconArrow,
  IconAssets,
  IconClock,
  IconShieldCheck,
} from "@/components/chrome/icons";
import { OPEN_STATES, type Severity } from "@/lib/types";

/* Tenant dashboard.
 *
 * Written for a reader who is not a security analyst: outcomes first (what
 * has been removed, what we are working on), the queue second, and no
 * operator-internal vocabulary — no agent audit, no provider
 * correspondence, no internal comments.
 *
 * The previous version opened with a four-up row of bare figures. It was
 * accurate and it answered nothing: a client arriving here wants to know
 * whether they are all right, and if not, what they are expected to do.
 * So the page now leads with a verdict and a single action, then the two
 * things actually waiting on someone, and only then the numbers. The
 * figures did not change; what changed is that they stopped being the
 * first thing the reader has to interpret.
 */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PortalDashboard({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* Everything this screen needs, resolved together so the page does not
     assemble itself a tile at a time. None of these calls passes a tenant
     id: the portal endpoints read the tenant from the session and take none
     (FR-POR-02). */
  const [principal, dash, openCases, allCases, reports, assets, trend] =
    await Promise.all([
      currentPrincipal(),
      portalDashboard(),
      portalCases({ openOnly: true, sort: "severity", limit: 6 }),
      portalCases({ limit: 400 }),
      portalReports(),
      portalAssets(),
      detectionTrend(),
    ]);

  const tenant = principal.tenant;
  if (!tenant) notFound();

  const counts = dash.counts;
  const mix = dash.severityMix;
  const open = openCases.slice(0, 6);
  const latest = reports.filter((r) => r.status === "issued")[0];

  const unclassified = assets.discovered.filter(
    (a) => a.classification === "owned_unconfirmed",
  ).length;

  // "In progress" is everything we have already acted on and are now
  // waiting out — past triage, not yet resolved.
  const inFlight = allCases.filter(
    (c) => OPEN_STATES.includes(c.state) && c.state !== "new" && c.state !== "triaged",
  ).length;

  const alert = counts.critical > 0;

  const sevLabels = {
    critical: t("severity.critical"),
    high: t("severity.high"),
    medium: t("severity.medium"),
    low: t("severity.low"),
    informational: t("severity.informational"),
  } as Record<Severity, string>;

  return (
    <>
      {/* ── Verdict ────────────────────────────────────────────────────
          The one thing a client reads if they read nothing else. The icon
          medallion and the figure both take the severity tone, so the
          answer is legible before any of the words are. */}
      <Card className="overflow-hidden">
        <div className="flex flex-col gap-5 p-5 sm:flex-row sm:items-center sm:gap-6 sm:p-6">
          <span
            aria-hidden
            className={cn(
              "marked inline-flex size-12 shrink-0 items-center justify-center rounded-md sm:size-14",
              alert ? "bg-crit-subtle text-crit-ink" : "bg-ok-subtle text-ok-ink",
            )}
            style={{
              ["--ring" as string]: alert ? "var(--color-crit-ring)" : "var(--color-ok-ring)",
            }}
          >
            {alert ? (
              <IconAlert className="size-6 sm:size-7" />
            ) : (
              <IconShieldCheck className="size-6 sm:size-7" />
            )}
          </span>

          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <h1 className="display text-head leading-tight">
              {alert ? t("portal.heroAttention") : t("portal.heroProtected")}
            </h1>
            <p className="max-w-[62ch] text-ui leading-relaxed text-ink-2">
              {t("portal.heroLine", {
                assets: fmtNum(tenant.monitoredAssets, locale),
                removed: fmtNum(tenant.removedTotal, locale),
              })}
            </p>
          </div>

          {/* The open/critical split as a figure rather than a stat tile:
              it is the subject of the headline, not a fifth statistic. */}
          <div className="flex shrink-0 items-center gap-6 border-t border-border pt-4 sm:border-s sm:border-t-0 sm:ps-6 sm:pt-0">
            <span className="flex flex-col gap-1.5">
              <span className="label">{t("portal.openNow")}</span>
              <span className="num self-start text-display font-semibold leading-none text-ink">
                {fmtNum(counts.open, locale)}
              </span>
            </span>
            {counts.critical ? (
              <span className="flex flex-col gap-1.5">
                <span className="label">{t("severity.critical")}</span>
                <span className="num self-start text-display font-semibold leading-none text-crit-ink">
                  {fmtNum(counts.critical, locale)}
                </span>
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 border-t border-border-subtle bg-sunken/50 px-5 py-3 sm:px-6">
          <LinkButton
            href={`/${locale}/portal/cases${alert ? "?sev=critical" : ""}`}
            variant="primary"
          >
            {alert ? t("portal.reviewCritical") : t("portal.yourCases")}
            <IconArrow className="size-[15px]" />
          </LinkButton>
          {latest ? (
            <LinkButton href={`/${locale}/portal/reports`}>{t("portal.viewReport")}</LinkButton>
          ) : null}
        </div>
      </Card>

      {/* ── What is waiting, and on whom ───────────────────────────────
          Two cards rather than four tiles: one for work sitting with the
          client and one for work sitting with us. Everything below is
          reference; these are the only two things that are actionable. */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <StatusCard
          href={`/${locale}/portal/assets`}
          icon="assets"
          tone={unclassified ? "accent" : "ok"}
          label={t("portal.needsYou")}
          value={fmtNum(unclassified, locale)}
          caption={unclassified ? t("portal.assetsToClassify") : t("portal.needsYouNone")}
          action={t("portal.classifyAction")}
        />
        <StatusCard
          href={`/${locale}/portal/cases`}
          icon="clock"
          tone="ink"
          label={t("portal.inProgress")}
          value={fmtNum(inFlight, locale)}
          caption={t("portal.inProgressHint")}
          action={t("common.viewAll")}
        />
      </div>

      {/* ── Reference ──────────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.5fr_1fr]">
        <Card>
          <CardHead title={t("dashboard.detectionTrend")} caption={t("portal.openCasesHint")} />
          <CardBody>
            <DetectionTrend
              data={trend}
              locale={locale}
              detectedLabel={t("cases.detected")}
              removedLabel={t("state.resolved_removed")}
            />
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("dashboard.severityMix")} />
          <CardBody>
            <SeverityDistribution
              data={mix}
              labels={sevLabels}
              locale={locale}
              total={counts.open}
              totalLabel={t("portal.openNow")}
            />
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHead
          title={t("portal.yourCases")}
          caption={t("portal.whatWeDid")}
          trailing={
            <Link
              href={`/${locale}/portal/cases`}
              className="tap t-fast inline-flex items-center gap-1 text-body font-medium text-accent-text hover:underline"
            >
              {t("common.viewAll")}
              <IconArrow className="size-[14px]" />
            </Link>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="580px">
            <thead>
              <tr>
                <TH width="112px">{t("severity.label")}</TH>
                <TH>{t("cases.identifier")}</TH>
                <TH width="168px" className="hidden sm:table-cell">
                  {t("abuse.label")}
                </TH>
                <TH width="148px">{t("state.label")}</TH>
                <TH width="86px" align="end">
                  {t("cases.detected")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {open.map((c) => (
                <tr key={c.id} className="row-hover">
                  <TD>
                    <SeverityChip severity={c.severity} label={sevLabels[c.severity]} size="sm" />
                  </TD>
                  <TD>
                    <Link href={`/${locale}/portal/cases/${c.id}`} className="group">
                      <span className="group-hover:underline">
                        <Identifier
                          value={c.identifier}
                          punycode={c.punycode}
                          confusable={c.confusable}
                        />
                      </span>
                      {/* The abuse type rides along with the identifier
                          once its own column drops out below `sm`. */}
                      <span className="mt-0.5 block text-meta text-ink-3 sm:hidden">
                        {t(`abuse.${c.abuseType}`)}
                      </span>
                    </Link>
                  </TD>
                  <TD className="hidden sm:table-cell">
                    <span className="text-body text-ink-2">{t(`abuse.${c.abuseType}`)}</span>
                  </TD>
                  <TD>
                    <StateChip state={c.state} label={t(`state.${c.state}`)} />
                  </TD>
                  <TD align="end">
                    <span className="num text-body text-ink-2">{age(c.firstDetected)}</span>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_minmax(0,340px)]">
        <Note tone="neutral">{t("portal.evidenceNote")}</Note>
        {latest ? (
          <Card tone="flush">
            <CardBody className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <span className="flex min-w-0 flex-col">
                <span className="label">{t("portal.latestReport")}</span>
                <span className="text-ui font-medium text-ink">
                  <span className="num">v{latest.version}</span>{" "}
                  <span className="text-ink-3">· {fsi(fmtDate(latest.generatedAt, locale))}</span>
                </span>
              </span>
              <LinkButton href={`/${locale}/portal/reports`} size="sm" variant="subtle">
                {t("common.download")}
              </LinkButton>
            </CardBody>
          </Card>
        ) : null}
      </div>
    </>
  );
}

/**
 * One of the two "what is waiting" cards.
 *
 * The whole card is the target, via an `::after` overlay on the inner link
 * rather than by wrapping the card in an anchor: that keeps the figure and
 * the caption out of the link's accessible name, so the link announces
 * "Classify" instead of "Needs you 3 assets awaiting your classification
 * Classify", while a thumb still gets the full 100px-tall hit area.
 */
function StatusCard({
  href,
  icon,
  tone,
  label,
  value,
  caption,
  action,
}: {
  href: string;
  icon: "assets" | "clock";
  tone: "accent" | "ok" | "ink";
  label: string;
  value: string;
  caption: string;
  action: string;
}) {
  const Icon = icon === "assets" ? IconAssets : IconClock;
  const toneClass = {
    accent: "bg-accent-subtle text-accent-text",
    ok: "bg-ok-subtle text-ok-ink",
    ink: "bg-sunken text-ink-2",
  }[tone];

  return (
    <Card as="div" interactive className="relative">
      <CardBody className="flex items-start gap-4 px-5 py-4">
        <span
          aria-hidden
          className={cn(
            "inline-flex size-10 shrink-0 items-center justify-center rounded-sm",
            toneClass,
          )}
        >
          <Icon className="size-[20px]" />
        </span>

        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="label">{label}</span>
          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="num text-head font-semibold leading-none text-ink">{value}</span>
            <span className="min-w-0 text-body leading-snug text-ink-3">{caption}</span>
          </span>
          <Link
            href={href}
            className="t-fast mt-1 inline-flex items-center gap-1 self-start text-body font-medium text-accent-text after:absolute after:inset-0 after:content-[''] hover:underline"
          >
            {action}
            <IconArrow className="size-[14px]" />
          </Link>
        </span>
      </CardBody>
    </Card>
  );
}
