import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listIntegrations } from "@/lib/data";
import { makeHref, toggleInList, type RawParams } from "@/lib/tableState";
import { fmtDateTime, fmtNum, fmtPct, relative } from "@/lib/format";
import type { Integration } from "@/lib/types";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  FilterChip,
  LinkButton,
  Meter,
  MilestoneTag,
  Note,
  Num,
  SectionHead,
  StatTile,
  StatusPill,
  Tag,
} from "@/components/ui/primitives";
import { IconExternal, IconKey, IconLock, IconPlug, IconRetry } from "@/components/chrome/icons";

/* Integrations (FR-API-07).
 *
 * The reason this screen exists in these words: every failure mode in this
 * product is silent. A stalled CT poller, an exhausted Meta quota and a dead
 * passive-DNS provider all present identically to a user — as "no new
 * findings". So each connector states what depends on it, in operational
 * terms, next to its status. "Passive DNS is down" means nothing to an
 * account manager; "the asset inventory stops growing and subdomain-takeover
 * risk is not re-checked" is something they can act on.
 *
 * The four states are deliberately four and not three. `not_configured` is
 * separated from `unavailable` because an M3 connector nobody has set up yet
 * is a configuration task, not an incident, and painting it red trains
 * people to ignore red.
 */

const STATUS_TONE = {
  available: "ok",
  degraded: "warn",
  unavailable: "bad",
  not_configured: "idle",
} as const;

const CATEGORIES = [
  "collection",
  "enrichment",
  "social",
  "mail",
  "ai",
  "outbound",
  "identity",
] as const;

function RateLimit({
  rate,
  locale,
  t,
}: {
  rate: NonNullable<Integration["rateLimit"]>;
  locale: "en" | "ar";
  t: (k: string) => string;
}) {
  const pct = rate.used / rate.limit;
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <span className="label">{t("integrations.quota")}</span>
        <span className="flex items-center gap-1.5 text-meta text-ink-2">
          {/* One <Num>, not two: `1,840 / 4,800` written as separate
              children reorders in Arabic. */}
          <Num>
            {fmtNum(rate.used, locale)} / {fmtNum(rate.limit, locale)}
          </Num>
          <span className="text-ink-3">
            (<Num>{fmtPct(pct, locale)}</Num>)
          </span>
        </span>
      </div>
      <Meter
        value={rate.used}
        max={rate.limit}
        tone={pct > 0.85 ? "crit" : pct > 0.6 ? "med" : "accent"}
        label={t("integrations.quota")}
      />
      <span className="text-meta text-ink-3">
        <Num>{rate.window}</Num> · {t("health.resets")}{" "}
        <DateText>{fmtDateTime(rate.resetsAt, locale)}</DateText>
      </span>
    </div>
  );
}

export const instant = false;

export default async function IntegrationsPage({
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

  /* The endpoints behind this screen each call `require('integration.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("integration.manage"))) {
    return <NotPermitted capability="integration.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";
  const base = `/${locale}/console/integrations`;
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const catFilter =
    (Array.isArray(sp.cat) ? sp.cat[0] : sp.cat)?.split(",").filter(Boolean) ?? [];

  const { items, summary: health } = await listIntegrations();
  const rows = catFilter.length
    ? items.filter((i) => catFilter.includes(i.category))
    : items;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("integrations.title")} caption={t("integrations.subtitle")} />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile
            caption={t("integrations.healthSummary")}
            value={`${fmtNum(health.available, locale)}/${fmtNum(health.total, locale)}`}
            hint={t("health.available")}
            tone="ok"
          />
          <StatTile
            caption={t("health.degraded")}
            value={fmtNum(health.degraded + health.unavailable, locale)}
            hint={`${fmtNum(health.unavailable, locale)} ${t("health.unavailable").toLowerCase()}`}
            tone={health.unavailable ? "crit" : "ink"}
          />
          <StatTile
            caption={t("common.notConfigured")}
            value={fmtNum(health.notConfigured, locale)}
            hint={t("integrations.ssoHint").split(".")[0]}
          />
          <StatTile
            caption={t("integrations.retries")}
            value={fmtNum(health.retries24h, locale)}
          />
        </CardBody>
      </Card>

      {/* ── API and sub-sections ─────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card>
          <CardHead title={t("integrations.apiSection")} dense />
          <CardBody className="flex flex-col gap-2.5 px-5 py-4">
            <div className="flex items-baseline gap-2">
              <span className="label">{t("integrations.apiVersion")}</span>
              <span className="ident text-ui font-medium text-ink">/api/v1/</span>
            </div>
            <p className="text-body leading-relaxed text-ink-3">{t("integrations.apiHint")}</p>
            <p className="text-body leading-relaxed text-ink-3">{t("integrations.openApiHint")}</p>
            {/* Was a button that went nowhere. The schema is real and the
                API serves it; naming the path is more use than a control
                this screen cannot route to, and it is the path an
                integrator puts in their own tooling anyway. */}
            <p className="flex items-baseline gap-2 text-body leading-relaxed text-ink-3">
              <IconExternal className="size-4 shrink-0 translate-y-0.5 text-ink-3" />
              <span>
                {t("integrations.schemaHint")}
              </span>
            </p>
          </CardBody>
        </Card>

        <Card interactive>
          <CardHead title={t("integrations.keysTitle")} dense />
          <CardBody className="flex flex-col gap-2.5 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-3">
              {t("integrations.keysSubtitle")}
            </p>
            <LinkButton href={`${base}/api-keys`} size="sm" variant="subtle" className="self-start">
              <IconKey className="size-4" />
              {t("integrations.keysTitle")}
            </LinkButton>
          </CardBody>
        </Card>

        <Card interactive>
          <CardHead title={t("integrations.webhooksTitle")} dense />
          <CardBody className="flex flex-col gap-2.5 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-3">
              {t("integrations.webhooksSubtitle")}
            </p>
            <LinkButton href={`${base}/webhooks`} size="sm" variant="subtle" className="self-start">
              <IconPlug className="size-4" />
              {t("integrations.webhooksTitle")}
            </LinkButton>
          </CardBody>
        </Card>
      </div>

      {/* ── Connector list ──────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("integrations.healthSummary")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {CATEGORIES.map((c) => (
                <FilterChip
                  key={c}
                  href={href({ cat: toggleInList(catFilter, c) })}
                  active={catFilter.includes(c)}
                >
                  {t(`integrations.categories.${c}`)}
                </FilterChip>
              ))}
            </div>
          }
        />
        <CardBody pad={false}>
          <ul className="flex flex-col">
            {rows.map((i) => (
              <li
                key={i.id}
                className="grid grid-cols-1 gap-x-6 gap-y-3 border-b border-border-subtle px-5 py-4 last:border-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,280px)]"
              >
                <div className="flex min-w-0 flex-col gap-2">
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
                    <span className="display min-w-0 truncate text-title">
                      {ar ? i.nameAr : i.name}
                    </span>
                    <StatusPill
                      tone={STATUS_TONE[i.status]}
                      label={
                        i.status === "not_configured"
                          ? t("common.notConfigured")
                          : t(`health.${i.status}`)
                      }
                    />
                    <MilestoneTag milestone={i.milestone} />
                    <Tag>{t(`integrations.categories.${i.category}`)}</Tag>
                    {i.perTenant ? <Tag tone="accent">{t("integrations.perTenant")}</Tag> : null}
                    {/* Named, not implied. A connector answered by a mock says
                        so here — because the one thing this screen must never
                        do is let synthetic data pass for a live integration. */}
                    {i.adapter?.includes(".mock.") ? (
                      <Tag tone="warn">{t("integrations.syntheticAdapter")}</Tag>
                    ) : null}
                  </div>

                  {/* The load-bearing sentence on this screen. */}
                  <p className="max-w-[86ch] text-body leading-relaxed text-ink-2">
                    <span className="label pe-1.5">{t("integrations.dependency")}:</span>
                    {ar ? i.dependencyAr : i.dependency}
                  </p>

                  <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-meta text-ink-3">
                    <span className="flex items-center gap-1.5">
                      <IconLock className="size-3.5 shrink-0" />
                      {t(`integrations.authKinds.${i.authKind}`)}
                    </span>
                    {i.lastSuccessAt ? (
                      <span>
                        {t("integrations.lastSuccess")}: {relative(i.lastSuccessAt, t)}
                      </span>
                    ) : null}
                    {i.retries24h ? (
                      <span
                        className={cn(
                          "flex items-center gap-1.5",
                          i.retries24h > 20 ? "font-medium text-crit-ink" : "",
                        )}
                      >
                        <IconRetry className="size-3.5 shrink-0" />
                        <Num>
                          {t("integrations.retries")}: {fmtNum(i.retries24h, locale)}
                        </Num>
                      </span>
                    ) : null}
                  </div>

                  {/* The last error is shown whenever one exists, including
                      on a connector that is currently fine: a source that
                      recovered after 44 retries is not the same as one that
                      never failed, and only this line distinguishes them. */}
                  {i.lastError ? (
                    <p
                      className={cn(
                        "rounded-e-sm border-s-2 px-2.5 py-1.5 text-meta leading-relaxed",
                        i.status === "available"
                          ? "border-s-border-strong bg-sunken/60 text-ink-3"
                          : "border-s-crit bg-crit-subtle/60 text-ink-2",
                      )}
                    >
                      <span className="label pe-1.5">{t("integrations.lastError")}:</span>
                      {ar ? i.lastErrorAr : i.lastError}
                      {i.lastErrorAt ? (
                        <>
                          {" · "}
                          <DateText>{fmtDateTime(i.lastErrorAt, locale)}</DateText>
                        </>
                      ) : null}
                    </p>
                  ) : null}
                </div>

                <div className="flex min-w-0 flex-col justify-between gap-3">
                  {i.rateLimit ? (
                    <RateLimit rate={i.rateLimit} locale={locale} t={t} />
                  ) : (
                    <span className="text-meta text-muted">{t("integrations.noQuota")}</span>
                  )}
                  {/* Three buttons stood here — configure, test, retry —
                      and there is no endpoint behind any of them, because a
                      connector is configured by the environment the
                      platform runs in rather than from a web page. What the
                      row can honestly show is which implementation is in
                      force, which is also what stops a green dashboard
                      implying a live integration. */}
                  {i.adapter ? (
                    <span className="ident text-micro leading-snug text-ink-3" dir="ltr">
                      {i.adapter}
                    </span>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>

      <Note tone="neutral">{t("integrations.connectorNote")}</Note>

      {/* ── SIEM and SSO, the two not-configured ones ────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead
            title={t("integrations.siemTitle")}
            dense
            trailing={<StatusPill tone="idle" label={t("common.notConfigured")} />}
          />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-2">{t("integrations.siemHint")}</p>
            <Link
              href={`${base}/webhooks`}
              className="t-fast self-start text-body font-medium text-accent-text hover:underline"
            >
              {t("integrations.webhooksTitle")}
            </Link>
          </CardBody>
        </Card>

        <Card>
          <CardHead
            title={t("integrations.ssoTitle")}
            dense
            trailing={<StatusPill tone="idle" label={t("common.notConfigured")} />}
          />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-2">{t("integrations.ssoHint")}</p>
            {/* No configure control, because there is nothing to configure
                yet and a button that explains itself only after being
                pressed is worse than a sentence. */}
            <Note tone="neutral">{t("integrations.ssoNote")}</Note>
          </CardBody>
        </Card>
      </div>

      <Note tone="warn">{t("integrations.degradedNote")}</Note>
    </div>
  );
}
