import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, caseCounts, getQuotas, listPackages, listTenants } from "@/lib/data";
import { daysUntil, fmtDate, fmtNum } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  LinkButton,
  Meter,
  Note,
  SectionHead,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";

/* Tenant administration. The claim being demonstrated is AC-M1-01: an
 * operator_admin configures a tenant end-to-end with no developer
 * involvement — so every limit, cadence and policy on the detail screen is
 * presented as editable configuration, not as a code constant. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

/* The limits the reference table shows, in the order a reader wants them.
   Taken from the limit vocabulary rather than from whatever keys a package
   happens to carry, so a tier missing one shows a dash instead of shifting
   every column along by one. */
const LIMIT_ROWS = ["domains", "handles", "takedowns", "interval"] as const;

/** Render one stored limit value.
 *
 * Limits are strings because "unlimited" is as valid a ceiling as "25", and
 * the cadence values are vocabulary rather than numbers. Both need their own
 * wording in each language; an unrecognised value is shown as it is stored,
 * because inventing a label for it would hide a configuration mistake.
 */
function limitValue(
  value: string | undefined,
  t: (k: string) => string,
): string {
  if (!value) return "—";
  const known: Record<string, string> = {
    unlimited: t("admin.limits.unlimited"),
    hourly: t("admin.hourly"),
    every_6h: t("admin.every_6h"),
    daily: t("admin.daily"),
  };
  return known[value] ?? value;
}

export default async function AdminPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('tenant.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("tenant.manage"))) {
    return <NotPermitted capability="tenant.manage" locale={locale} t={t} />;
  }

  const [tenants, packages] = await Promise.all([listTenants(), listPackages()]);

  /* Every roadmap feature any tier advertises, de-duplicated. RISK-04: three
     capabilities the package table sells to Pro and Enterprise are not
     delivered in this engagement, and they are held as data on the package so
     this notice follows the packages rather than a sentence in this file. */
  const roadmapFeatures = [
    ...new Set(packages.flatMap((pkg) => pkg.roadmapFeatures)),
  ];

  /* Counts and quotas per tenant, resolved together. They cannot be fetched
     inside the render callback below — a server component renders
     synchronously once its data is in hand. */
  const rows = await Promise.all(
    tenants.map(async (tenant) => ({
      tenant,
      counts: await caseCounts(tenant.id),
      quotas: await getQuotas(tenant.id),
    })),
  );

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("admin.tenantsTitle")}
        caption={t("admin.tenantsSubtitle")}
        trailing={
          <div className="flex flex-wrap gap-2">
            <LinkButton href={`/${locale}/console/admin/users`} size="sm">
              {t("nav.users")}
            </LinkButton>
            <LinkButton href={`/${locale}/console/admin/templates`} size="sm">
              {t("nav.templates")}
            </LinkButton>
            <LinkButton href={`/${locale}/console/admin/playbooks`} size="sm">
              {t("nav.playbooks")}
            </LinkButton>
            <LinkButton
              href={`/${locale}/console/admin/new`}
              variant="primary"
              size="sm"
            >
              {t("admin.newTenant")}
            </LinkButton>
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {rows.map(({ tenant: x, counts, quotas }) => {
          const domainQuota = quotas.find((q) => q.key === "domains");
          /* Within sixty days of expiry. Measured against the real clock:
             this was pinned to 21 November 2026, so the warning fired or
             stayed silent according to a date in the source rather than to
             when the authorisation actually runs out. */
          const seedExpiring =
            x.brandSeedExpires && daysUntil(x.brandSeedExpires) < 60;

          return (
            <Card key={x.id}>
              <CardBody className="flex flex-col gap-4 px-5 py-4">
                <div className="flex items-start justify-between gap-4">
                  <Link
                    href={`/${locale}/console/admin/${x.id}`}
                    className="group flex min-w-0 items-center gap-3"
                  >
                    <TenantMark mark={x.mark} accent={x.accent} size="lg" />
                    <span className="flex min-w-0 flex-col">
                      <span className="display truncate text-subhead group-hover:underline">
                        {locale === "ar" ? x.nameAr : x.name}
                      </span>
                      <span className="truncate text-body text-ink-3">
                        {locale === "ar" ? x.sectorAr : x.sector}
                      </span>
                    </span>
                  </Link>

                  <span className="flex shrink-0 flex-col items-end gap-1">
                    <span className="rounded-sm border border-border-strong bg-sunken px-1.5 py-0.5 text-meta font-semibold uppercase tracking-wide text-ink-2">
                      {t(`admin.${x.tier}`)}
                    </span>
                    <span
                      className={cn(
                        "flex items-center gap-1.5 text-meta font-medium",
                        x.lifecycle === "active" ? "text-ok-ink" : "text-med-ink",
                      )}
                    >
                      <span
                        aria-hidden
                        className={cn(
                          "inline-block size-1.5 rounded-full",
                          x.lifecycle === "active" ? "bg-ok" : "bg-med",
                        )}
                      />
                      {t(`admin.${x.lifecycle}`)}
                    </span>
                  </span>
                </div>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-y border-border py-3 sm:grid-cols-4">
                  {[
                    [t("dashboard.openCases"), fmtNum(counts.open, locale), counts.critical > 0],
                    [t("severity.critical"), fmtNum(counts.critical, locale), counts.critical > 0],
                    [t("portal.protectedAssets"), fmtNum(x.monitoredAssets, locale), false],
                    [t("portal.removedTotal"), fmtNum(x.removedTotal, locale), false],
                  ].map(([label, value, alert]) => (
                    <div key={label as string} className="flex min-w-0 flex-col gap-0.5">
                      <dt className="label truncate">{label}</dt>
                      <dd
                        className={cn(
                          "num text-subhead font-medium leading-none",
                          alert ? "text-crit-ink" : "text-ink",
                        )}
                      >
                        {value}
                      </dd>
                    </div>
                  ))}
                </dl>

                <div className="flex flex-col gap-2.5">
                  {domainQuota?.usageOf ? (
                    <div className="flex flex-col gap-1">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="label truncate">{t("admin.limits.domains")}</span>
                        <span className="num shrink-0 text-meta text-ink-2">
                          {fmtNum(domainQuota.usage ?? 0, locale)} /{" "}
                          {fmtNum(domainQuota.usageOf, locale)}
                          {domainQuota.overridden ? (
                            <span className="ms-1.5 rounded-xs border border-accent-border bg-accent-subtle px-1 py-px font-sans text-micro font-bold uppercase tracking-wider text-accent-text">
                              {t("admin.overridden")}
                            </span>
                          ) : null}
                        </span>
                      </div>
                      <Meter
                        value={domainQuota.usage ?? 0}
                        max={domainQuota.usageOf}
                        tone={
                          (domainQuota.usage ?? 0) / domainQuota.usageOf > 0.9 ? "crit" : "accent"
                        }
                      />
                    </div>
                  ) : null}

                  <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-meta">
                    <span className="text-ink-3">
                      {t("admin.cadence")}:{" "}
                      <span className="font-medium text-ink-2">{t(`admin.${x.cadence}`)}</span>
                    </span>
                    <span className="text-ink-3">
                      {t("admin.holdTimer")}:{" "}
                      <span className="num font-medium text-ink-2">
                        {fmtNum(x.holdMinutes, locale)} min
                      </span>
                    </span>
                  </div>

                  {/* Brand-seed authorisation gates takedown submission, so
                      a missing or expiring one is an operational blocker and
                      says so here rather than failing at submission time. */}
                  {x.brandSeedExpires ? (
                    <p
                      className={cn(
                        "text-meta",
                        seedExpiring ? "font-medium text-med-ink" : "text-ink-3",
                      )}
                    >
                      {t("admin.brandSeed")}: {t("admin.expires")}{" "}
                      {fmtDate(x.brandSeedExpires, locale)}
                    </p>
                  ) : (
                    <p className="text-meta font-medium text-crit-ink">
                      {t("admin.brandSeed")}: {t("common.none")} — {t("admin.brandSeedHint")}
                    </p>
                  )}
                </div>
              </CardBody>
            </Card>
          );
        })}
      </div>

      {/* Package reference, read from /platform/packages.
          The limits were four rows of literals here while the same figures
          were being served as data (FR-QTA-01) — so a tier re-scoped through
          the API went on being advertised at its old ceiling on this screen,
          which is the one an operator reads before quoting a client. */}
      <Card>
        <CardHead title={t("admin.quotas")} caption={t("admin.quotasSubtitle")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("admin.limit")}</TH>
                {packages.map((pkg) => (
                  <TH key={pkg.id} width="150px" align="end">
                    {locale === "ar" ? pkg.nameAr || pkg.name : pkg.name}
                  </TH>
                ))}
              </tr>
            </thead>
            <tbody>
              {LIMIT_ROWS.map((limitName) => (
                <tr key={limitName}>
                  <TD>
                    <span className="text-body text-ink">
                      {t(`admin.limits.${limitName}`)}
                    </span>
                  </TD>
                  {packages.map((pkg) => (
                    <TD key={pkg.id} align="end">
                      <span className="num text-body text-ink-2">
                        {limitValue(pkg.limits[limitName], t)}
                      </span>
                    </TD>
                  ))}
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {roadmapFeatures.length > 0 && (
        <Note tone="warn">
          {t("admin.roadmapNotice")}
          {" "}
          {roadmapFeatures.join(locale === "ar" ? "، " : ", ")}
        </Note>
      )}
    </div>
  );
}
