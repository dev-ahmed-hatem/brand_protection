import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, caseCounts, getQuotas, listTenants } from "@/lib/data";
import { fmtDate, fmtNum } from "@/lib/format";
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

  const tenants = await listTenants();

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
          const seedExpiring =
            x.brandSeedExpires &&
            new Date(x.brandSeedExpires).getTime() - new Date("2026-11-21").getTime() <
              60 * 86_400_000;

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

      {/* Package reference. Kept visible because the limits are data, and
          because three advertised Pro/Enterprise features are not delivered
          in this engagement — the footnote is deliberate. */}
      <Card>
        <CardHead title={t("admin.quotas")} caption={t("admin.quotasSubtitle")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("admin.limit")}</TH>
                <TH width="130px" align="end">
                  {t("admin.basic")}
                </TH>
                <TH width="130px" align="end">
                  {t("admin.pro")}
                </TH>
                <TH width="170px" align="end">
                  {t("admin.enterprise")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {[
                [t("admin.limits.domains"), "5", "25", "100"],
                [t("admin.limits.handles"), "5", "20", "100"],
                [t("admin.limits.takedowns"), "10", "50", locale === "ar" ? "غير محدود" : "Unlimited"],
                [t("admin.limits.interval"), t("admin.daily"), t("admin.every_6h"), t("admin.hourly")],
              ].map(([limit, basic, pro, ent]) => (
                <tr key={limit}>
                  <TD>
                    <span className="text-body text-ink">{limit}</span>
                  </TD>
                  <TD align="end">
                    <span className="num text-body text-ink-2">{basic}</span>
                  </TD>
                  <TD align="end">
                    <span className="num text-body text-ink-2">{pro}</span>
                  </TD>
                  <TD align="end">
                    <span className="num text-body text-ink-2">{ent}</span>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <Note tone="warn">
        {locale === "ar"
          ? "مراقبة الويب المظلم ومتاجر التطبيقات والنشر داخل مقر العميل مُدرجة كبنود في خطة الطريق ولا تُسلَّم في هذه المرحلة."
          : "Dark web monitoring, app store monitoring and on-premise deployment are roadmap items and are not delivered in this phase."}
      </Note>
    </div>
  );
}
