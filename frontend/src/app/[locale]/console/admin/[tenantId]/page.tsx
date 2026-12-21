import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import {
  can,
  caseCounts,
  getQuotas,
  getScanRun,
  listTenants,
  scanCandidates,
} from "@/lib/data";
import {
  listAllowlist,
  listAssets,
  listCefTargets,
  listDiscoveredAssets,
} from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum, relative } from "@/lib/format";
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
  Num,
  StatusPill,
  TableWrap,
  Tag,
  TD,
  TenantMark,
  TH,
} from "@/components/ui/primitives";
import { Disclosure } from "@/components/chrome/interactive";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import { CefTargetPanel } from "@/components/domain/integrationForms";
import { RunScanPanel, ScanResult } from "@/components/domain/detectionForms";
import {
  BrandAuthorisationPanel,
  DestroyKeysPanel,
  EscalationPolicyPanel,
  LifecyclePanel,
  QuotaOverridePanel,
  TenantConfigPanel,
} from "@/components/domain/adminForms";
import {
  AddAssetPanel,
  AllowlistPanel,
  AssetActiveToggle,
  AssetPanel,
  ClassifyDiscoveredPanel,
  RemoveAllowlistPanel,
  TypeCadencePanel,
} from "@/components/domain/assetForms";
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
    /* The id of a scan run that has just finished. An outcome rather than a
       panel: the run is durable, so the press leaves a link and the screen
       re-reads what it did instead of remembering it. `safeBack` strips the
       key from a returned-to URL, so one press never inherits the last
       one's result. */
    ran?: string;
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
  const discovered = await listDiscoveredAssets(tenant.id);
  const cefTargets = await listCefTargets(tenant.id);

  const back = `/${locale}/console/admin/${encodeURIComponent(tenant.id)}`;
  const panel = query.act ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));
  /* True when the open panel — or the refusal — belongs to this row. */
  const open = (act: string, rowId?: string) =>
    panel === act && (rowId === undefined || query.id === rowId);
  const rowError = (rowId: string) => (query.id === rowId ? error : undefined);

  /* The asset and allowlist panels are opened against a row, so the subject
     is resolved here rather than inside the table. A `?id=` naming a row
     that is not on this tenant's screen resolves to nothing and the panel
     does not open — the same answer the endpoint would give, reached without
     rendering a form first to find out. */
  const openAsset = panel === "asset" ? assets.find((a) => a.id === query.id) : undefined;
  const openEntry =
    panel === "allowlist-remove" ? allowlist.find((a) => a.id === query.id) : undefined;
  const openDiscovered =
    panel === "classify" ? discovered.find((d) => d.id === query.id) : undefined;
  const unclassified = discovered.filter(
    (d) => d.classification === "owned_unconfirmed",
  ).length;

  /* Starting a scan is narrower than reading this screen. `tenant.manage`
     above is super_admin; `asset.configure` is super_admin and
     operator_admin, so somebody can legitimately be here and not press this.
     Where that is so the header says which capability is missing rather than
     drawing a control the endpoint would refuse (FR-RBAC-02) — the same
     treatment the operations screen gives the identical trigger. */
  const canScan = await can("asset.configure");

  /* FR-TEN-05: scanning stops at suspended and beyond, checked in `run_scan`
     itself so a manual press cannot bypass it. Drawing the control for a
     stopped client would offer a press whose only outcome is a refusal. */
  const scanning = tenant.lifecycle === "onboarding" || tenant.lifecycle === "active";

  /* A finished run, read back rather than remembered. An id that no longer
     resolves renders nothing instead of failing the page — a stale link is a
     link somebody kept, not an error. The row limit covers a console-run
     pass whole, since the server caps a manual scan at 500 per asset;
     `ScanResult` says so when it is nonetheless a slice. */
  const ranRun = query.ran ? await getScanRun(query.ran) : undefined;
  const ranCandidates = ranRun
    ? await scanCandidates(ranRun.id, { limit: 500 })
    : undefined;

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
                <TH width="96px" align="end" srLabel={t("common.actions")} />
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
                <DataRow label={t("admin.authorisingParty")}>
                  {(locale === "ar" ? tenant.brandSeedPartyAr : tenant.brandSeedParty) ||
                    tenant.brandSeedParty ||
                    "—"}
                </DataRow>
                <DataRow label={t("admin.authorisationDocument")}>
                  {tenant.brandSeedDocument || "—"}
                </DataRow>
                {/* The reference that stood here was composed in the browser
                    from the tenant's two-letter mark and a fixed year —
                    BSA-XX-2026-04 — and matched nothing. The document hash is
                    the identifier that exists, and it is the one a reader can
                    check against the file they are holding. */}
                <DataRow label={t("admin.documentHash")} mono>
                  {tenant.brandSeedSha256
                    ? `${tenant.brandSeedSha256.slice(0, 16)}…`
                    : t("admin.documentHashMissing")}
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

      {/* Monitored assets and cadence.
          Two things read together: what is watched, and how often each one
          actually scans. The cadence column names the level that resolved it
          (FR-SCH-02) as well as the answer — "daily" on its own does not
          tell an operator whether clearing this asset's override would
          change anything. */}
      {open("asset-new") ? (
        <AddAssetPanel
          tenantId={tenant.id}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {open("cadence") ? (
        <TypeCadencePanel
          tenantId={tenant.id}
          assetType={query.id ?? "domain"}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {openAsset ? (
        <AssetPanel
          asset={openAsset}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={rowError(openAsset.id)}
        />
      ) : null}

      {/* Scanning this client now.
          The panel and the result are the operations screen's own components,
          rendered here against the same endpoint — a second implementation of
          either would be a second place for the permutation cap and the
          rejection breakdown to drift. What differs is only where the trigger
          sits: operations carries one row per client and this page *is* the
          client, so the control needs no `?id=` and the panel opens on the
          tenant the route already resolved.

          It lives in this card rather than the header because these are the
          assets it sweeps: `run_scan` reads the active domains, brand terms
          and email domains below, and a scan started from a screen that does
          not show them is a press with no visible subject. The cadence in
          this table is the same work on a timer. */}
      {open("scan") ? (
        <RunScanPanel
          tenant={tenant}
          assets={assets}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {ranRun && ranCandidates ? (
        <ScanResult
          run={ranRun}
          tenant={tenant}
          candidates={ranCandidates.items}
          total={ranCandidates.total}
          t={t}
          locale={locale}
          base={back}
        />
      ) : null}

      <Card>
        <CardHead
          title={t("admin.cadence")}
          caption={t("admin.cadenceSubtitle")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {/* Three states, three different things to say, as the
                  operations table does for the identical trigger: a stopped
                  client gets the reason, a viewer without the capability gets
                  the capability, and everybody else gets the control. */}
              {!scanning ? (
                <span className="text-micro text-ink-3">
                  {t("operations.scanningStoppedHint").split(".")[0]}
                </span>
              ) : canScan ? (
                <ActionLink href={`${back}?act=scan`} title={t("assets.scanNowHint")}>
                  {t("assets.scanNow")}
                </ActionLink>
              ) : (
                <span className="text-micro text-ink-3">
                  {t("actions.needsCapability", { capability: "asset.configure" })}
                </span>
              )}
              <ActionLink href={`${back}?act=cadence`}>
                {t("assets.setTypeCadence")}
              </ActionLink>
              <ActionLink href={`${back}?act=asset-new`} variant="primary">
                {t("assets.add")}
              </ActionLink>
            </div>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          {assets.length ? (
            <TableWrap minWidth="760px">
              <thead>
                <tr>
                  <TH>{t("admin.assetType")}</TH>
                  <TH width="184px">{t("cases.identifier")}</TH>
                  <TH width="188px">{t("admin.cadence")}</TH>
                  <TH width="88px" align="center">
                    {t("assets.monitoring")}
                  </TH>
                  <TH width="84px" align="end">
                    {""}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {assets.map((a) => (
                  <tr key={a.id}>
                    <TD>
                      <span className="block text-body text-ink">
                        {locale === "ar" ? a.labelAr || a.label : a.label}
                      </span>
                      <span className="block text-meta text-ink-3">
                        {t(`admin.assetTypes.${a.assetType}`)}
                        {a.severityFloor
                          ? ` · ${t("assets.floorSet", {
                              severity: t(`severity.${a.severityFloor}`),
                            })}`
                          : ""}
                      </span>
                    </TD>
                    <TD>
                      <span className="ident text-body text-ink-2">{a.value}</span>
                    </TD>
                    <TD>
                      <span className="flex flex-col gap-0.5">
                        <span className="flex items-center gap-2">
                          <span className="text-body text-ink">
                            {t(`admin.${a.effectiveCadence}`)}
                          </span>
                          {a.cadenceOverride ? (
                            <span className="rounded-xs border border-accent-border bg-accent-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-accent-text">
                              {t("admin.override")}
                            </span>
                          ) : null}
                        </span>
                        <span className="text-micro text-ink-3">
                          {t("assets.resolvedFrom", {
                            source: t(`operations.cadenceSources.${a.cadenceSource}`),
                          })}
                        </span>
                      </span>
                    </TD>
                    <TD align="center">
                      {/* A switch, not a bin. The DELETE route only
                          deactivates too — findings reference the asset
                          that produced them — so the reversible control is
                          the honest one here. Retiring an asset is in the
                          panel, where the sentence explaining it fits. */}
                      <AssetActiveToggle asset={a} t={t} locale={locale} back={back} />
                    </TD>
                    <TD align="end">
                      <ActionLink href={`${back}?act=asset&id=${encodeURIComponent(a.id)}`}>
                        {t("common.edit")}
                      </ActionLink>
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          ) : (
            <div className="flex flex-col items-center gap-1 px-4 py-8 text-center">
              <p className="text-ui text-ink-2">{t("assets.noAssets")}</p>
              <p className="text-body text-ink-3">{t("assets.noAssetsHint")}</p>
            </div>
          )}
        </CardBody>
      </Card>

      {/* Allowlist.
          Drawn even when empty now, unlike before: the control that adds the
          first entry lives in this card's header, and a card that appears
          only once it has contents has nowhere to put it. */}
      {open("allowlist") ? (
        <AllowlistPanel
          tenantId={tenant.id}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {openEntry ? (
        <RemoveAllowlistPanel
          entry={openEntry}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={rowError(openEntry.id)}
        />
      ) : null}

      <Card>
        <CardHead
          title={t("admin.allowlist")}
          caption={t("admin.allowlistHint")}
          dense
          trailing={
            <ActionLink href={`${back}?act=allowlist`}>{t("assets.allowlistAdd")}</ActionLink>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          {allowlist.length ? (
            <TableWrap minWidth="720px">
              <thead>
                <tr>
                  <TH>{t("assets.pattern")}</TH>
                  <TH width="230px">{t("assets.note")}</TH>
                  <TH width="168px">{t("assets.source")}</TH>
                  <TH width="104px" align="end">
                    {""}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {allowlist.map((a) => (
                  <tr key={a.id}>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="ident text-body font-medium text-ink">
                          {a.pattern}
                        </span>
                        <span className="text-micro text-ink-3">
                          {t(`assets.patternTypes.${a.patternType}`)}
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="text-body text-ink-2">
                        {locale === "ar" ? a.noteAr || a.note : a.note}
                      </span>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="truncate text-body text-ink-3">{a.addedBy}</span>
                        <span className="text-micro text-ink-3">
                          {t(`assets.allowlistSources.${a.source}`)}
                        </span>
                      </span>
                    </TD>
                    <TD align="end">
                      <ActionLink
                        href={`${back}?act=allowlist-remove&id=${encodeURIComponent(a.id)}`}
                        variant="danger"
                      >
                        {t("common.remove")}
                      </ActionLink>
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

      {/* Discovered inventory (FR-EASM-03).
          Directly above the suppression note and directly below the
          allowlist, because confirming a host here writes an allowlist
          entry there (AC-M2-05) — the two tables are one story read
          downwards. */}
      {openDiscovered ? (
        <ClassifyDiscoveredPanel
          discovered={openDiscovered}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={rowError(openDiscovered.id)}
        />
      ) : null}

      {discovered.length ? (
        <Card>
          <CardHead
            title={t("portal.assetInventory")}
            caption={t("portal.assetInventorySubtitle")}
            dense
            trailing={
              unclassified ? (
                <span className="text-meta text-accent-text">
                  {fmtNum(unclassified, locale)} {t("portal.assetsToClassify")}
                </span>
              ) : null
            }
          />
          <CardBody pad={false} className="px-2 py-2">
            <TableWrap minWidth="720px">
              <thead>
                <tr>
                  <TH>{t("cases.identifier")}</TH>
                  <TH width="150px" align="start">
                    {t("caseDetail.ipAddress")}
                  </TH>
                  <TH width="186px">{t("portal.classify")}</TH>
                  <TH width="104px" align="end">
                    {""}
                  </TH>
                </tr>
              </thead>
              <tbody>
                {discovered.map((d) => (
                  <tr key={d.id}>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        {/* Never a link: a discovered host can turn out to
                            be the abusive one, and this screen follows the
                            same rule as the evidence panel. */}
                        <span className="ident truncate text-body font-medium text-ink">
                          {d.host}
                        </span>
                        <span className="text-micro text-ink-3">
                          {t("cases.detected")}:{" "}
                          <DateText>{fmtDate(d.firstSeen, locale)}</DateText>
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="ident text-meta text-ink-2">{d.ip}</span>
                    </TD>
                    <TD>
                      <StatusPill
                        tone={
                          d.classification === "owned_confirmed"
                            ? "ok"
                            : d.classification === "owned_unconfirmed"
                              ? "warn"
                              : "idle"
                        }
                        label={t(`portal.classifications.${d.classification}`)}
                      />
                    </TD>
                    <TD align="end">
                      <ActionLink
                        href={`${back}?act=classify&id=${encodeURIComponent(d.id)}`}
                        variant={
                          d.classification === "owned_unconfirmed" ? "primary" : "default"
                        }
                      >
                        {t("assets.classify")}
                      </ActionLink>
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          </CardBody>
        </Card>
      ) : null}

      {/* Suppressions are cross-tenant work and live on the operations
          screen, where they can be read against the scan queue that will
          raise them again. This says where rather than repeating the table
          on every client's screen. */}
      <Note tone="accent">{t("admin.suppressionHint")}</Note>

      {/* ── SIEM forwarding (FR-API-06) ────────────────────────────────
          Per-tenant, so it lives here with the rest of this client's
          configuration rather than on the cross-tenant integration
          registry — the same reasoning that kept the asset controls off a
          second cross-tenant screen. */}
      <Card>
        <CardHead
          title={t("integrations.cefTargets")}
          caption={t("integrations.cefHint")}
          dense
          trailing={
            <ActionLink href={`${back}?act=cef`}>{t("integrations.newCefTarget")}</ActionLink>
          }
        />
        {cefTargets.length ? (
          <CardBody pad={false} className="px-2 py-2">
            <TableWrap minWidth="760px">
              <thead>
                <tr>
                  <TH>{t("integrations.collectorHost")}</TH>
                  <TH width="150px">{t("integrations.protocol")}</TH>
                  <TH width="120px">{t("integrations.sent24h")}</TH>
                  <TH width="120px">{t("integrations.failed24h")}</TH>
                  <TH width="150px">{t("integrations.lastSuccess")}</TH>
                </tr>
              </thead>
              <tbody>
                {cefTargets.map((target) => (
                  <tr key={target.id} className="border-b border-border-subtle last:border-0">
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="ident text-ui text-ink" dir="ltr">
                          {target.host}:{target.port}
                        </span>
                        {target.lastError ? (
                          <span className="text-meta leading-snug text-crit-ink">
                            {target.lastError}
                          </span>
                        ) : null}
                      </span>
                    </TD>
                    <TD>
                      <span className="flex flex-wrap items-center gap-1.5">
                        <Tag mono tone={target.protocol === "udp" ? "warn" : "neutral"}>
                          {target.protocol}
                        </Tag>
                        <StatusPill
                          tone={target.isActive ? "ok" : "idle"}
                          label={target.isActive ? t("common.enabled") : t("common.disabled")}
                        />
                      </span>
                    </TD>
                    <TD>
                      <Num className="text-body text-ink-2">
                        {fmtNum(target.sent24h, locale)}
                      </Num>
                    </TD>
                    <TD>
                      <Num
                        className={cn(
                          "text-body",
                          target.failed24h ? "font-medium text-crit-ink" : "text-ink-3",
                        )}
                      >
                        {fmtNum(target.failed24h, locale)}
                      </Num>
                    </TD>
                    <TD>
                      <span className="text-body text-ink-2">
                        {target.lastSentAt ? relative(target.lastSentAt, t) : t("common.never")}
                      </span>
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
          </CardBody>
        ) : (
          <CardBody className="px-5 py-4">
            <p className="text-body text-ink-3">{t("integrations.cefEmpty")}</p>
          </CardBody>
        )}
      </Card>

      {open("cef") ? (
        <CefTargetPanel
          tenantId={tenant.id}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}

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
