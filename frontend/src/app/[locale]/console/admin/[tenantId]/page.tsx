import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, caseCounts, getQuotas, listTenants } from "@/lib/data";
import { listAllowlist, listAssets } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  DataRow,
  DateText,
  LinkButton,
  Meter,
  Note,
  StatusPill,
  TableWrap,
  TD,
  TenantMark,
  TH,
} from "@/components/ui/primitives";
import { Disclosure } from "@/components/chrome/interactive";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  BrandAuthorisationPanel,
  DestroyKeysPanel,
  EscalationPolicyPanel,
  LifecyclePanel,
  QuotaOverridePanel,
  TenantConfigPanel,
} from "@/components/domain/adminForms";
import { rotateKeyAction } from "@/lib/tenantActions";
import { errorMessage } from "@/lib/formResult";

/* No `generateStaticParams`: nothing on this route is prerendered. The ids
   are per-tenant data behind an authenticated endpoint, so there is no
   build-time answer to "which ones?" — and guessing one would bake a client
   into the build. Cache Components rejects an empty list outright, which is
   the same conclusion stated by the framework. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function TenantAdminPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string; tenantId: string }>;
  /* Which panel is open, on which subject, and the refusal from the last
     attempt at it. `id` names a quota limit where one is being overridden,
     and the tenant otherwise — the quota table has many rows and each can
     hold an open panel, so `act` alone is not enough. */
  searchParams: Promise<{
    act?: string;
    id?: string;
    created?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale, tenantId } = await params;
  if (!isLocale(locale)) notFound();
  const tenant = (await listTenants()).find((x) => x.id === tenantId);
  if (!tenant) notFound();

  const t = makeT(locale);
  const query = await searchParams;

  /* The endpoints behind this screen each call `require('tenant.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("tenant.manage"))) {
    return <NotPermitted capability="tenant.manage" locale={locale} t={t} />;
  }

  const quotas = await getQuotas(tenant.id);
  const counts = await caseCounts(tenant.id);
  /* Both reads are already scoped to this tenant by the server, so there is
     no client-side filter to get wrong. */
  const assets = await listAssets(tenant.id);
  const allowlist = await listAllowlist(tenant.id);

  const back = `/${locale}/console/admin/${encodeURIComponent(tenant.id)}`;
  const panel = query.act ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));
  /* True when the open panel — or the refusal — belongs to this row. */
  const open = (act: string, rowId?: string) =>
    panel === act && (rowId === undefined || query.id === rowId);
  const rowError = (rowId: string) => (query.id === rowId ? error : undefined);

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{locale === "ar" ? tenant.nameAr : tenant.name}</span>
      </nav>

      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="flex min-w-0 items-center gap-3.5">
          <TenantMark mark={tenant.mark} accent={tenant.accent} size="lg" />
          <div className="min-w-0">
            <h1 className="display text-head leading-tight">
              {locale === "ar" ? tenant.nameAr : tenant.name}
            </h1>
            <p className="text-body text-ink-3">
              {locale === "ar" ? tenant.sectorAr : tenant.sector} · {t(`admin.${tenant.tier}`)} ·{" "}
              {t(`admin.${tenant.lifecycle}`)}
            </p>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-1.5">
          {/* These two were inert buttons labelled with the screen they
              should have reached. They are anchors now that those screens
              exist. */}
          <LinkButton href={`/${locale}/console/admin/users`} size="sm">
            {t("admin.users")}
          </LinkButton>
          <LinkButton href={`/${locale}/console/admin/templates`} size="sm">
            {t("admin.ccLists")}
          </LinkButton>
          <ActionLink href={`${back}?act=lifecycle`}>{t("admin.lifecycle")}</ActionLink>
          <ActionLink href={`${back}?act=config`} variant="primary">
            {t("admin.configuration")}
          </ActionLink>
        </div>
      </div>

      {/* Onboarding continues here, so say so on arrival rather than
          leaving a new client looking finished. */}
      {query.created !== undefined ? (
        <Note tone="good">{t("admin.createdContinue")}</Note>
      ) : null}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {open("config") ? (
        <TenantConfigPanel
          tenant={tenant}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {open("escalation") ? (
        <EscalationPolicyPanel
          tenant={tenant}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {open("lifecycle") ? (
        <LifecyclePanel
          tenant={tenant}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {open("brand") ? (
        <BrandAuthorisationPanel
          tenantId={tenant.id}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {open("destroy") ? (
        <DestroyKeysPanel
          tenant={tenant}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}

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
                      <span className="text-body text-ink">{t(`admin.limits.${q.key}`)}</span>
                      {q.overridden ? (
                        <span className="rounded-xs border border-accent-border bg-accent-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-accent-text">
                          {t("admin.overridden")}
                        </span>
                      ) : null}
                    </span>
                    {q.history.length ? (
                      <div className="mt-1.5">
                        <Disclosure
                          summary={
                            <span className="text-meta">
                              {t("admin.changeHistory")} ({q.history.length})
                            </span>
                          }
                        >
                          <ul className="flex flex-col gap-2 border-s-2 border-s-border ps-3">
                            {q.history.map((h, i) => (
                              <li key={i} className="flex flex-col gap-0.5">
                                <span className="text-meta text-ink-2">
                                  <span className="font-medium text-ink">{h.by}</span>{" "}
                                  {t("admin.from")} <span className="num">{h.from}</span>{" "}
                                  {t("admin.to")} <span className="num font-medium">{h.to}</span>
                                </span>
                                <span className="date text-micro text-ink-3">
                                  {fmtDateTime(h.at, locale)}
                                </span>
                                <span className="text-meta italic leading-snug text-ink-3">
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
                        "num text-body",
                        q.overridden ? "text-ink-3 line-through" : "text-ink-2",
                      )}
                    >
                      {q.packageValue}
                    </span>
                  </TD>
                  <TD align="end">
                    <span className="num text-body font-medium text-ink">
                      {q.effectiveValue}
                    </span>
                  </TD>
                  <TD>
                    {q.usageOf ? (
                      <span className="flex flex-col gap-1">
                        <span className="num text-meta text-ink-2">
                          {fmtNum(q.usage ?? 0, locale)} / {fmtNum(q.usageOf, locale)}
                        </span>
                        <Meter
                          value={q.usage ?? 0}
                          max={q.usageOf}
                          tone={(q.usage ?? 0) / q.usageOf > 0.9 ? "crit" : "accent"}
                        />
                      </span>
                    ) : q.usage != null ? (
                      <span className="num text-meta text-ink-2">
                        {fmtNum(q.usage, locale)}
                      </span>
                    ) : (
                      <span className="text-meta text-muted">—</span>
                    )}
                  </TD>
                  <TD align="end">
                    <ActionLink href={`${back}?act=quota&id=${q.key}`}>
                      {t("admin.override")}
                    </ActionLink>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
        {panel === "quota" && query.id ? (
          <CardBody className="border-t border-border-subtle px-5 py-4">
            {quotas
              .filter((q) => q.key === query.id)
              .map((q) => (
                <QuotaOverridePanel
                  key={q.key}
                  tenantId={tenant.id}
                  quota={q}
                  t={t}
                  locale={locale}
                  back={back}
                  closeHref={back}
                  error={rowError(q.key)}
                />
              ))}
          </CardBody>
        ) : null}
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Escalation policy ──────────────────────────────────────────
            This panel is where the specification's one genuine contradiction
            lives. The default is hold_indefinitely; auto_proceed exists but
            is off, and changing it is an audited event. The warning is not
            decoration — it is the control. */}
        <Card>
          <CardHead
            title={t("admin.escalation")}
            dense
            trailing={
              <ActionLink href={`${back}?act=escalation`}>{t("common.edit")}</ActionLink>
            }
          />
          <CardBody className="flex flex-col gap-3 px-5 py-1">
            {/* Values, not controls. Editing happens in the panel above,
                which keeps the warning next to the one setting it is about
                rather than next to a row somebody is merely reading. */}
            <dl className="flex flex-col">
              <DataRow label={t("admin.holdTimer")}>
                <span className="num">{fmtNum(tenant.holdMinutes, locale)} min</span>
              </DataRow>
              <DataRow label={t("admin.timeoutPolicy")}>
                <span
                  className={cn(
                    "font-medium",
                    tenant.timeoutPolicy === "auto_proceed" ? "text-crit-ink" : "text-ink-2",
                  )}
                >
                  {t(
                    tenant.timeoutPolicy === "auto_proceed"
                      ? "admin.autoProceed"
                      : "admin.holdIndefinitely",
                  )}
                </span>
              </DataRow>
              <DataRow label={t("admin.fourEyes")}>
                {tenant.fourEyesRequired ? t("common.yes") : t("common.no")}
              </DataRow>
            </dl>
            {/* Shown only when it is true of this client. A standing warning
                about a setting that is off is a warning people learn to
                read past. */}
            {tenant.timeoutPolicy === "auto_proceed" ? (
              <div className="pb-3">
                <Note tone="bad">{t("admin.autoProceedOn")}</Note>
              </div>
            ) : null}
          </CardBody>
        </Card>

        {/* ── Brand-seed authorisation ─────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("admin.brandSeed")}
            caption={t("admin.brandSeedHint")}
            dense
            trailing={
              tenant.brandSeedExpires ? (
                <ActionLink href={`${back}?act=brand`}>{t("admin.renew")}</ActionLink>
              ) : null
            }
          />
          <CardBody className="flex flex-col gap-3 px-5 py-1">
            {tenant.brandSeedExpires ? (
              <dl className="flex flex-col">
                <DataRow label={t("common.verified")}>
                  <span className="font-medium text-ok-ink">{t("common.yes")}</span>
                </DataRow>
                <DataRow label={t("admin.expires")}>
                  <DateText>{fmtDate(tenant.brandSeedExpires, locale)}</DateText>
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
                  <ActionLink href={`${back}?act=brand`} variant="primary">
                    {t("admin.brandSeed")}
                  </ActionLink>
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
                      <span className="block text-body text-ink">
                        {locale === "ar" ? a.labelAr : a.label}
                      </span>
                      <span className="block text-meta text-ink-3">
                        {t(`admin.assetTypes.${a.assetType}`)}
                      </span>
                    </TD>
                    <TD>
                      <span className="ident text-body text-ink-2">{a.value}</span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-2">
                        <span className="text-body text-ink">{t(`admin.${a.effectiveCadence}`)}</span>
                        {a.cadenceOverride ? (
                          <span className="rounded-xs border border-accent-border bg-accent-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-accent-text">
                            {t("admin.override")}
                          </span>
                        ) : null}
                      </span>
                    </TD>
                    <TD align="center">
                      {/* Read-only here. Turning an asset off and changing
                          its cadence are the asset screen's, and that
                          endpoint is wired with the rest of the asset
                          slice — a switch here that did nothing would be
                          the thing this pass is removing. */}
                      <StatusPill
                        tone={a.isActive ? "ok" : "idle"}
                        label={t(a.isActive ? "common.enabled" : "common.disabled")}
                      />
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          ) : (
            <p className="px-4 py-8 text-center text-ui text-ink-3">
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
                      <span className="ident text-body font-medium text-ink">{a.pattern}</span>
                    </TD>
                    <TD>
                      <span className="text-body text-ink-2">
                        {locale === "ar" ? a.noteAr : a.note}
                      </span>
                    </TD>
                    <TD>
                      <span className="text-body text-ink-3">
                        {a.addedBy}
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

      {/* ── Keys ─────────────────────────────────────────────
          Last, and visually separate, because the second control here is
          the only action on the platform with nothing behind it. */}
      <Card>
        <CardHead title={t("admin.keys")} caption={t("admin.keysHint")} dense />
        <CardBody className="flex flex-wrap items-center gap-3 px-5 py-4">
          <ActionButton
            action={rotateKeyAction}
            fields={{ tenantId: tenant.id }}
            locale={locale}
            back={back}
            label={t("admin.rotateKey")}
            title={t("admin.rotateKeyHint")}
          />
          {/* Offered only once the client is closed, which is what the
              server requires too: shredding a live client is far more
              likely to be a mistake than an intention. */}
          {tenant.lifecycle === "closed" ? (
            <ActionLink href={`${back}?act=destroy`} variant="danger">
              {t("admin.destroyKeys")}
            </ActionLink>
          ) : (
            <span className="text-meta text-ink-3">{t("admin.destroyWhenClosed")}</span>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
