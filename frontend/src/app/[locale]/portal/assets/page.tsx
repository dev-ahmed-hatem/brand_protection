import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { can, portalAssets } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { portalClassifyAssetAction } from "@/lib/portalActions";
import { ageDays, fmtDate, fmtNum } from "@/lib/format";
import {
  makeHref,
  paginate,
  readTableState,
  sortRows,
  toggleInList,
  type RawParams,
} from "@/lib/tableState";
import { DataTable, tableLabels, type Column } from "@/components/ui/DataTable";
import {
  ActionButton,
  ActionLink,
  Context,
  Panel,
  Submit,
} from "@/components/domain/formShell";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  FieldLabel,
  FilterChip,
  Note,
  Num,
  SectionHead,
  Select,
  StatTile,
} from "@/components/ui/primitives";
import type { DiscoveredAsset } from "@/lib/types";

/* EASM asset inventory, shown to the tenant.
 *
 * Two jobs at once: it gives the tenant an asset register (an NCA ECC
 * asset-management control), and every asset the tenant confirms as theirs
 * is added to the allowlist — which removes the platform's single largest
 * source of false positives. Saying so on the screen is what makes the
 * classification work feel worth doing. */

export const instant = false;

const CLASSES = ["owned_confirmed", "owned_unconfirmed", "third_party", "not_ours"] as const;

const CLASS_TONE: Record<string, string> = {
  owned_confirmed: "border-ok/25 bg-ok-subtle text-ok-ink",
  owned_unconfirmed: "border-med-ring/30 bg-med-subtle text-med-ink",
  third_party: "border-accent-border bg-accent-subtle text-accent-text",
  not_ours: "border-border bg-sunken text-ink-3",
};

export default async function PortalAssetsPage({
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
  const base = `/${locale}/portal/assets`;

  const state = readTableState(sp, { defaultSort: "host", defaultDir: "asc", listKeys: ["cls"] });

  /* Sorting, paging and filtering all preserve the query, which is what
     makes a view shareable — but the open panel and the last refusal are
     not part of the view. Carried along, a filter press would reopen a panel
     on a row that is no longer on screen, and a success would still be
     showing the previous failure. So they are cleared on every table link
     and travel only on the links that mean to open one. */
  const panelKeys = { act: null, id: null, error: null, m: null, mAr: null };
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, { ...panelKeys, ...patch });

  const act = typeof sp.act === "string" ? sp.act : "";
  const rowId = typeof sp.id === "string" ? sp.id : "";
  const error = errorMessage(locale, {
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  }, t("actions.failed"));

  /* FR-EASM-03 puts this decision with the operator *or* the tenant, and on
     the tenant side it is the administrator's: reading the inventory and
     changing it are different rights, exactly as they are for confirming
     remediation. A viewer sees the inventory and is told who can classify
     it rather than shown buttons that would be refused. The endpoint
     re-checks on the call (FR-RBAC-02). */
  const canClassify = await can("asset.classify_own");

  const all = (await portalAssets()).discovered;
  const unconfirmed = all.filter((a) => a.classification === "owned_unconfirmed");
  const confirmed = all.filter((a) => a.classification === "owned_confirmed");
  const expiring = all.filter(
    (a) => a.certExpiry && ageDays(a.certExpiry) > -45 && ageDays(a.certExpiry) < 0,
  );

  const filtered = all.filter(
    (a) => !state.lists.cls.length || state.lists.cls.includes(a.classification),
  );

  const sorted = sortRows(filtered, state, {
    host: (a) => a.host,
    ip: (a) => a.ip,
    source: (a) => a.source,
    expiry: (a) => (a.certExpiry ? new Date(a.certExpiry).getTime() : 0),
    cls: (a) => a.classification,
  });

  const { rows, page, total } = paginate(sorted, state);

  /* Where a classification returns the client to: this page with its filter
     and sort intact, and without the panel that posted. `safeBack` strips
     the panel keys on the way through, so this is the view they were on. */
  const backTo = href({});
  const openRow = act === "classify" ? all.find((a) => a.id === rowId) : undefined;

  const columns: Array<Column<DiscoveredAsset>> = [
    {
      key: "host",
      label: t("cases.identifier"),
      sortable: true,
      cell: (a) => (
        <>
          <span className="ident block text-body font-medium text-ink">{a.host}</span>
          <span className="block text-meta text-ink-3">
            {t("cases.detected")}: <DateText>{fmtDate(a.firstSeen, locale)}</DateText>
          </span>
        </>
      ),
    },
    {
      key: "ip",
      label: t("caseDetail.ipAddress"),
      sortable: true,
      width: "132px",
      hideBelow: "md",
      cell: (a) => <span className="ident text-meta text-ink-2">{a.ip}</span>,
    },
    {
      key: "source",
      label: t("findings.source"),
      sortable: true,
      width: "142px",
      hideBelow: "lg",
      cell: (a) => (
        <span className="text-body text-ink-3">
          {a.source === "ct"
            ? t("findings.sources.ct")
            : locale === "ar"
              ? "DNS السلبي"
              : "Passive DNS"}
        </span>
      ),
    },
    {
      key: "expiry",
      label: t("portal.certExpiry"),
      sortable: true,
      width: "158px",
      hideBelow: "sm",
      cell: (a) => {
        const days = a.certExpiry ? -ageDays(a.certExpiry) : null;
        const soon = days != null && days < 45;
        if (!a.certExpiry) return <span className="text-body text-muted">—</span>;
        return (
          <span className="flex flex-col gap-0.5">
            <DateText className={cn("text-meta", soon ? "font-medium text-crit-ink" : "text-ink-2")}>
              {fmtDate(a.certExpiry, locale)}
            </DateText>
            {soon ? (
              <span className="text-micro font-medium text-crit-ink">
                {t("portal.expiringSoon")} <Num>({fmtNum(days!, locale)}d)</Num>
              </span>
            ) : (
              <span className="truncate text-micro text-ink-3">{a.certIssuer}</span>
            )}
          </span>
        );
      },
    },
    {
      key: "cls",
      label: t("portal.classify"),
      sortable: true,
      width: "178px",
      /* A pill on every row, including the undecided ones. It was a dropdown
         here, which read as forty open questions in a column; the choice now
         lives in a panel, and the column is scannable again. */
      cell: (a) => (
        <span
          className={cn(
            "inline-flex items-center rounded-pill border px-2 py-0.5 text-meta font-medium",
            CLASS_TONE[a.classification],
          )}
        >
          {t(`portal.classifications.${a.classification}`)}
        </span>
      ),
    },
    {
      key: "action",
      label: "",
      srLabel: t("common.actions"),
      align: "end",
      width: "208px",
      /* "Ours" is the answer most of the time and is complete in itself, so
         it is one press. The other three are a choice between named things,
         which is a panel — and the panel is also the way back from a
         decision made in haste. */
      cell: (a) =>
        !canClassify ? null : (
          <span className="flex flex-wrap items-center justify-end gap-1.5">
            {a.classification === "owned_unconfirmed" ? (
              <ActionButton
                action={portalClassifyAssetAction}
                fields={{ discoveredId: a.id, classification: "owned_confirmed" }}
                locale={locale}
                back={backTo}
                label={t("portal.confirmOwnership")}
                variant="primary"
              />
            ) : null}
            <ActionLink href={href({ act: "classify", id: a.id })}>
              {t("assets.classify")}
            </ActionLink>
          </span>
        ),
    },
  ];

  return (
    <>
      <SectionHead
        title={t("portal.assetInventory")}
        caption={t("portal.assetInventorySubtitle")}
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile caption={t("common.total")} value={fmtNum(all.length, locale)} />
          <StatTile
            caption={t("portal.classifications.owned_confirmed")}
            value={fmtNum(confirmed.length, locale)}
            tone="ok"
          />
          <StatTile
            caption={t("portal.classifications.owned_unconfirmed")}
            value={fmtNum(unconfirmed.length, locale)}
            hint={t("portal.confirmOwnershipHint")}
            tone={unconfirmed.length ? "accent" : "ink"}
          />
          <StatTile
            caption={t("portal.expiringSoon")}
            value={fmtNum(expiring.length, locale)}
            hint={t("portal.certExpiry")}
            tone={expiring.length ? "crit" : "ink"}
          />
        </CardBody>
      </Card>

      {openRow ? (
        <Panel
          title={t("assets.classify")}
          hint={t("assets.classifyHint")}
          closeHref={backTo}
          t={t}
          error={error}
        >
          <form action={portalClassifyAssetAction} className="flex flex-col gap-4">
            <Context locale={locale} back={backTo} />
            <input type="hidden" name="discoveredId" value={openRow.id} />

            <div className="flex flex-col gap-1">
              <span className="text-meta text-ink-3">{t("cases.identifier")}</span>
              <p className="ident text-ui font-medium text-ink">{openRow.host}</p>
            </div>

            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("assets.classifyHint")}>{t("portal.classify")}</FieldLabel>
              <Select
                name="classification"
                value={openRow.classification}
                required
                options={CLASSES.map((c) => ({
                  value: c,
                  label: t(`portal.classifications.${c}`),
                }))}
              />
            </label>

            <Submit label={t("assets.classifyAction")} t={t} closeHref={backTo} />
          </form>
        </Panel>
      ) : null}
      {error && !openRow ? <Note tone="bad">{error}</Note> : null}

      <Card>
        <CardHead
          title={t("portal.assetInventory")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-1.5">
              {CLASSES.map((c) => (
                <FilterChip
                  key={c}
                  href={href({ cls: toggleInList(state.lists.cls, c), page: null })}
                  active={state.lists.cls.includes(c)}
                  count={all.filter((a) => a.classification === c).length}
                >
                  {t(`portal.classifications.${c}`)}
                </FilterChip>
              ))}
              {state.lists.cls.length ? (
                <Link
                  href={base}
                  className="t-fast ms-1 text-body font-medium text-accent-text hover:underline"
                >
                  {t("common.clearAll")}
                </Link>
              ) : null}
            </div>
          }
        />
        <DataTable
          rows={rows}
          columns={columns}
          state={state}
          page={page}
          total={total}
          href={href}
          labels={tableLabels(t)}
          rowKey={(a) => a.id}
          minWidth={canClassify ? "780px" : "620px"}
        />
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* A viewer gets the inventory and a sentence naming who can change
            it, rather than controls that would be refused on every press. */}
        {canClassify ? (
          <Note tone="good">{t("portal.confirmOwnershipHint")}</Note>
        ) : (
          <Note tone="neutral">{t("assets.viewerCannotClassify")}</Note>
        )}
        <Note tone="neutral">
          {locale === "ar"
            ? "الاكتشاف سلبي بالكامل: من سجلات شفافية الشهادات ومن DNS. لا يُجرى أي فحص للمنافذ ولا تقييم للثغرات."
            : "Discovery is entirely passive — certificate transparency and DNS only. No port scanning and no vulnerability assessment is performed."}
        </Note>
      </div>
    </>
  );
}
