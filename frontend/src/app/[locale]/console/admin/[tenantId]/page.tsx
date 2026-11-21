import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { caseCounts, getQuotas, listTenants } from "@/lib/data";
import { ALLOWLIST, MONITORED_ASSETS } from "@/lib/mock/ops";
import { TENANTS } from "@/lib/mock/tenants";
import { fmtDate, fmtDateTime, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  DataRow,
  FieldLabel,
  Meter,
  Note,
  SectionHead,
  Select,
  TD,
  TH,
  TableWrap,
  TenantMark,
  Toggle,
  cn,
} from "@/components/ui/primitives";
import { Disclosure } from "@/components/chrome/interactive";

export async function generateStaticParams() {
  return TENANTS.map((x) => ({ tenantId: x.id }));
}

export default async function TenantAdminPage({
  params,
}: {
  params: Promise<{ locale: string; tenantId: string }>;
}) {
  const { locale, tenantId } = await params;
  if (!isLocale(locale)) notFound();
  const tenant = listTenants().find((x) => x.id === tenantId);
  if (!tenant) notFound();

  const t = makeT(locale);
  const quotas = getQuotas(tenant.id);
  const counts = caseCounts(tenant.id);
  const assets = MONITORED_ASSETS.filter((a) => a.tenantId === tenant.id);
  const allowlist = ALLOWLIST.filter((a) => a.tenantId === tenant.id);

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-[12.5px] text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <svg viewBox="0 0 16 16" aria-hidden className="size-2.5 rtl:-scale-x-100">
          <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="text-ink-2">{locale === "ar" ? tenant.nameAr : tenant.name}</span>
      </nav>

      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 items-center gap-3.5">
          <TenantMark mark={tenant.mark} accent={tenant.accent} size="lg" />
          <div className="min-w-0">
            <h1 className="display text-[22px] leading-tight">
              {locale === "ar" ? tenant.nameAr : tenant.name}
            </h1>
            <p className="text-[12.5px] text-ink-3">
              {locale === "ar" ? tenant.sectorAr : tenant.sector} · {t(`admin.${tenant.tier}`)} ·{" "}
              {t(`admin.${tenant.lifecycle}`)}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 gap-1.5">
          <Button size="sm">{t("admin.users")}</Button>
          <Button size="sm">{t("admin.ccLists")}</Button>
          <Button variant="primary" size="sm">
            {t("common.save")}
          </Button>
        </div>
      </div>

      {/* ── Quotas and overrides ────────────────────────────────────────
          Every limit independently overridable, with a visible change
          history naming who changed what, from what, to what, and why. */}
      <Card>
        <CardHead title={t("admin.quotas")} caption={t("admin.quotasSubtitle")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("admin.limit")}</TH>
                <TH width="128px" align="end">
                  {t("admin.packageLimit")}
                </TH>
                <TH width="128px" align="end">
                  {t("admin.effective")}
                </TH>
                <TH width="180px">{t("admin.usage")}</TH>
                <TH width="96px" align="end" />
              </tr>
            </thead>
            <tbody>
              {quotas.map((q) => (
                <tr key={q.key}>
                  <TD>
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-[12.5px] text-ink">{t(`admin.limits.${q.key}`)}</span>
                      {q.overridden ? (
                        <span className="rounded-[2px] border border-accent-line bg-accent-soft px-1 py-px text-[9.5px] font-bold uppercase tracking-wider text-accent-ink">
                          {t("admin.overridden")}
                        </span>
                      ) : null}
                    </span>
                    {q.history.length ? (
                      <div className="mt-1.5">
                        <Disclosure
                          summary={
                            <span className="text-[11.5px]">
                              {t("admin.changeHistory")} ({q.history.length})
                            </span>
                          }
                        >
                          <ul className="flex flex-col gap-2 border-s-2 border-s-line ps-3">
                            {q.history.map((h, i) => (
                              <li key={i} className="flex flex-col gap-0.5">
                                <span className="text-[11.5px] text-ink-2">
                                  <span className="font-medium text-ink">{h.by}</span>{" "}
                                  {t("admin.from")} <span className="num">{h.from}</span>{" "}
                                  {t("admin.to")} <span className="num font-medium">{h.to}</span>
                                </span>
                                <span className="num text-[10.5px] text-ink-3">
                                  {fmtDateTime(h.at, locale)}
                                </span>
                                <span className="text-[11.5px] italic leading-snug text-ink-3">
                                  {t("admin.reason")}: {locale === "ar" ? h.reasonAr : h.reason}
                                </span>
                              </li>
                            ))}
                          </ul>
                        </Disclosure>
                      </div>
                    ) : null}
                  </TD>
                  <TD align="end">
                    <span
                      className={cn(
                        "num text-[12.5px]",
                        q.overridden ? "text-ink-3 line-through" : "text-ink-2",
                      )}
                    >
                      {q.packageValue}
                    </span>
                  </TD>
                  <TD align="end">
                    <span className="num text-[12.5px] font-medium text-ink">
                      {q.effectiveValue}
                    </span>
                  </TD>
                  <TD>
                    {q.usageOf ? (
                      <span className="flex flex-col gap-1">
                        <span className="num text-[11.5px] text-ink-2">
                          {fmtNum(q.usage ?? 0, locale)} / {fmtNum(q.usageOf, locale)}
                        </span>
                        <Meter
                          value={q.usage ?? 0}
                          max={q.usageOf}
                          tone={(q.usage ?? 0) / q.usageOf > 0.9 ? "crit" : "accent"}
                        />
                      </span>
                    ) : q.usage != null ? (
                      <span className="num text-[11.5px] text-ink-2">
                        {fmtNum(q.usage, locale)}
                      </span>
                    ) : (
                      <span className="text-[11.5px] text-muted">—</span>
                    )}
                  </TD>
                  <TD align="end">
                    <Button size="sm" variant="quiet">
                      {t("admin.override")}
                    </Button>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Escalation policy ──────────────────────────────────────────
            This panel is where the specification's one genuine contradiction
            lives. The default is hold_indefinitely; auto_proceed exists but
            is off, and changing it is an audited event. The warning is not
            decoration — it is the control. */}
        <Card>
          <CardHead title={t("admin.escalation")} dense />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("admin.holdTimer")}</FieldLabel>
                <Select
                  value={String(tenant.holdMinutes)}
                  options={[
                    { value: "15", label: "15 min" },
                    { value: "30", label: "30 min" },
                    { value: "45", label: "45 min" },
                    { value: "60", label: "60 min" },
                  ]}
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <FieldLabel>{t("admin.timeoutPolicy")}</FieldLabel>
                <Select
                  value={tenant.timeoutPolicy}
                  options={[
                    { value: "hold_indefinitely", label: t("admin.holdIndefinitely") },
                    { value: "auto_proceed", label: t("admin.autoProceed") },
                  ]}
                />
              </label>
            </div>

            <Note tone="warn">{t("admin.timeoutWarning")}</Note>

            <div className="flex items-center justify-between gap-4 border-t border-line pt-3.5">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-[12.5px] font-medium text-ink">{t("admin.fourEyes")}</span>
                <span className="text-[11.5px] text-ink-3">
                  {t("review.groups.approvalsHint")}
                </span>
              </span>
              <Toggle on={tenant.fourEyesRequired} label={t("admin.fourEyes")} />
            </div>
          </CardBody>
        </Card>

        {/* ── Brand-seed authorisation ─────────────────────────────────── */}
        <Card>
          <CardHead title={t("admin.brandSeed")} caption={t("admin.brandSeedHint")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-1">
            {tenant.brandSeedExpires ? (
              <dl className="flex flex-col">
                <DataRow label={t("common.verified")}>
                  <span className="font-medium text-ok">{t("common.yes")}</span>
                </DataRow>
                <DataRow label={t("admin.expires")}>
                  {fmtDate(tenant.brandSeedExpires, locale)}
                </DataRow>
                <DataRow label={t("cases.reference")} mono>
                  BSA-{tenant.mark}-2026-04
                </DataRow>
                <DataRow label={t("dashboard.openCases")}>
                  <span className="num">{fmtNum(counts.open, locale)}</span>
                </DataRow>
              </dl>
            ) : (
              <div className="py-4">
                <Note tone="warn">
                  {locale === "ar"
                    ? "لا يوجد تفويض مُسجَّل. إرسال طلبات الإزالة محجوب لهذا العميل حتى يُرفع التفويض."
                    : "No authorisation on record. Takedown submission is blocked for this tenant until one is uploaded."}
                </Note>
                <div className="mt-3">
                  <Button size="sm" variant="primary">
                    {t("admin.brandSeed")}
                  </Button>
                </div>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      {/* ── Monitored assets and cadence ──────────────────────────────── */}
      <Card>
        <CardHead title={t("admin.cadence")} caption={t("admin.cadenceSubtitle")} dense />
        <CardBody pad={false} className="px-2 py-2">
          {assets.length ? (
            <TableWrap>
              <thead>
                <tr>
                  <TH>{t("admin.assetType")}</TH>
                  <TH width="184px">{t("cases.identifier")}</TH>
                  <TH width="148px">{t("admin.cadence")}</TH>
                  <TH width="96px" align="center">
                    {t("scoring.enabled")}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {assets.map((a) => (
                  <tr key={a.id}>
                    <TD>
                      <span className="block text-[12.5px] text-ink">
                        {locale === "ar" ? a.labelAr : a.label}
                      </span>
                      <span className="block text-[11px] text-ink-3">
                        {t(`admin.assetTypes.${a.type}`)}
                      </span>
                    </TD>
                    <TD>
                      <span className="ident text-[12px] text-ink-2">{a.value}</span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-2">
                        <span className="text-[12px] text-ink">{t(`admin.${a.cadence}`)}</span>
                        {a.override ? (
                          <span className="rounded-[2px] border border-accent-line bg-accent-soft px-1 py-px text-[9.5px] font-bold uppercase tracking-wider text-accent-ink">
                            {t("admin.override")}
                          </span>
                        ) : null}
                      </span>
                    </TD>
                    <TD align="center">
                      <Toggle on={a.active} label={t("scoring.enabled")} />
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          ) : (
            <p className="px-4 py-8 text-center text-[13px] text-ink-3">
              {t("common.noResults")}
            </p>
          )}
        </CardBody>
      </Card>

      {/* ── Allowlist ──────────────────────────────────────────────────── */}
      {allowlist.length ? (
        <Card>
          <CardHead title={t("admin.allowlist")} caption={t("admin.allowlistHint")} dense />
          <CardBody pad={false} className="px-2 py-2">
            <TableWrap>
              <thead>
                <tr>
                  <TH>{t("cases.identifier")}</TH>
                  <TH width="230px">{t("caseDetail.summary")}</TH>
                  <TH width="188px">{t("admin.changedBy")}</TH>
                </tr>
              </thead>
              <tbody>
                {allowlist.map((a) => (
                  <tr key={a.id}>
                    <TD>
                      <span className="ident text-[12px] font-medium text-ink">{a.value}</span>
                    </TD>
                    <TD>
                      <span className="text-[12px] text-ink-2">
                        {locale === "ar" ? a.noteAr : a.note}
                      </span>
                    </TD>
                    <TD>
                      <span className="text-[12px] text-ink-3">
                        {locale === "ar" ? a.addedByAr : a.addedBy}
                      </span>
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          </CardBody>
        </Card>
      ) : null}

      <Note tone="accent">{t("admin.suppressionHint")}</Note>
    </div>
  );
}
