import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listDiscoveredAssets, portalTenantId } from "@/lib/data";
import { ageDays, fmtDate, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Note,
  Num,
  SectionHead,
  Select,
  StatTile,
  TD,
  TH,
  TableWrap,
  cn,
} from "@/components/ui/primitives";

/* EASM asset inventory, shown to the tenant.
 *
 * Two jobs at once: it gives the tenant an asset register (an NCA ECC
 * asset-management control), and every asset the tenant confirms as theirs
 * is added to the allowlist — which removes the platform's single largest
 * source of false positives. Saying so on the screen is what makes the
 * classification work feel worth doing. */

const CLASS_TONE = {
  owned_confirmed: "border-ok/35 bg-ok-soft text-ok",
  owned_unconfirmed: "border-med/40 bg-med-soft text-med-ink",
  third_party: "border-accent-line bg-accent-soft text-accent-ink",
  not_ours: "border-line bg-surface-2 text-ink-3",
} as const;

export default async function PortalAssetsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const assets = listDiscoveredAssets(portalTenantId);
  const unconfirmed = assets.filter((a) => a.classification === "owned_unconfirmed");
  const confirmed = assets.filter((a) => a.classification === "owned_confirmed");
  const expiring = assets.filter(
    (a) => a.certExpiry && ageDays(a.certExpiry) > -45 && ageDays(a.certExpiry) < 0,
  );

  return (
    <div className="flex flex-col gap-5">
      <SectionHead
        title={t("portal.assetInventory")}
        caption={t("portal.assetInventorySubtitle")}
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-4">
          <StatTile caption={t("common.total")} value={fmtNum(assets.length, locale)} />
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

      <Card>
        <CardHead
          title={t("portal.assetInventory")}
          caption={`${assets.length} ${t("common.results")}`}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("cases.identifier")}</TH>
                <TH width="124px">{t("caseDetail.ipAddress")}</TH>
                <TH width="134px">{t("findings.source")}</TH>
                <TH width="148px">{t("portal.certExpiry")}</TH>
                <TH width="188px">{t("portal.classify")}</TH>
                <TH width="128px" align="end" />
              </tr>
            </thead>
            <tbody>
              {assets.map((a) => {
                const daysToExpiry = a.certExpiry ? -ageDays(a.certExpiry) : null;
                const soon = daysToExpiry != null && daysToExpiry < 45;
                return (
                  <tr key={a.id} className="row-hover">
                    <TD>
                      <span className="ident block text-[12.5px] font-medium text-ink">
                        {a.host}
                      </span>
                      <span className="block text-[11px] text-ink-3">
                        {t("cases.detected")}: {fmtDate(a.firstSeen, locale)}
                      </span>
                    </TD>
                    <TD>
                      <span className="ident text-[11.5px] text-ink-2">{a.ip}</span>
                    </TD>
                    <TD>
                      <span className="text-[12px] text-ink-3">
                        {a.source === "ct"
                          ? t("findings.sources.ct")
                          : locale === "ar"
                            ? "DNS السلبي"
                            : "Passive DNS"}
                      </span>
                    </TD>
                    <TD>
                      {a.certExpiry ? (
                        <span className="flex flex-col gap-0.5">
                          <span
                            className={cn(
                              "num text-[11.5px]",
                              soon ? "font-medium text-crit-ink" : "text-ink-2",
                            )}
                          >
                            {fmtDate(a.certExpiry, locale)}
                          </span>
                          {soon ? (
                            <span className="text-[10.5px] font-medium text-crit-ink">
                              {t("portal.expiringSoon")}{" "}
                              <Num>({fmtNum(daysToExpiry!, locale)}d)</Num>
                            </span>
                          ) : (
                            <span className="truncate text-[10.5px] text-ink-3">
                              {a.certIssuer}
                            </span>
                          )}
                        </span>
                      ) : (
                        <span className="text-[12px] text-muted">—</span>
                      )}
                    </TD>
                    <TD>
                      {a.classification === "owned_unconfirmed" ? (
                        <Select
                          value={a.classification}
                          options={(
                            [
                              "owned_confirmed",
                              "owned_unconfirmed",
                              "third_party",
                              "not_ours",
                            ] as const
                          ).map((c) => ({
                            value: c,
                            label: t(`portal.classifications.${c}`),
                          }))}
                        />
                      ) : (
                        <span
                          className={cn(
                            "inline-flex items-center rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[11.5px] font-medium",
                            CLASS_TONE[a.classification],
                          )}
                        >
                          {t(`portal.classifications.${a.classification}`)}
                        </span>
                      )}
                    </TD>
                    <TD align="end">
                      {a.classification === "owned_unconfirmed" ? (
                        <Button variant="primary" size="sm">
                          {t("portal.confirmOwnership")}
                        </Button>
                      ) : null}
                    </TD>
                  </tr>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Note tone="good">{t("portal.confirmOwnershipHint")}</Note>
        <Note tone="neutral">
          {locale === "ar"
            ? "الاكتشاف سلبي بالكامل: من سجلات شفافية الشهادات ومن DNS. لا يُجرى أي فحص للمنافذ ولا تقييم للثغرات."
            : "Discovery is entirely passive — certificate transparency and DNS only. No port scanning and no vulnerability assessment is performed."}
        </Note>
      </div>
    </div>
  );
}
