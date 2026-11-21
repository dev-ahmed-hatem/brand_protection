import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { portalCases } from "@/lib/data";
import { age, fmtDate, fmtNum } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  EmptyState,
  Identifier,
  Note,
  SectionHead,
  SeverityChip,
  StateChip,
  TD,
  TH,
  TableWrap,
} from "@/components/ui/primitives";

export default async function PortalCasesPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const all = portalCases({ sort: "severity" });
  const open = all.filter((c) =>
    !["resolved_removed", "resolved_rejected", "closed_false_positive", "closed_no_action"].includes(
      c.state,
    ),
  );
  const closed = all.filter((c) => !open.includes(c));

  return (
    <div className="flex flex-col gap-6">
      <SectionHead
        title={t("portal.yourCases")}
        caption={t("cases.subtitle")}
        trailing={
          <span className="text-[12.5px] text-ink-3">
            <span className="num font-medium text-ink">{fmtNum(open.length, locale)}</span>{" "}
            {t("portal.openNow")} ·{" "}
            <span className="num">{fmtNum(closed.length, locale)}</span>{" "}
            {t("state.resolved_removed").toLowerCase()}
          </span>
        }
      />

      <CaseTable
        title={t("portal.openNow")}
        rows={open}
        locale={locale}
        t={t}
        emptyTitle={t("review.allClear")}
      />

      {closed.length ? (
        <CaseTable
          title={t("portal.removedTotal")}
          rows={closed.slice(0, 20)}
          locale={locale}
          t={t}
          emptyTitle={t("common.noResults")}
          muted
        />
      ) : null}

      <Note tone="neutral">{t("portal.evidenceNote")}</Note>
    </div>
  );
}

function CaseTable({
  title,
  rows,
  locale,
  t,
  emptyTitle,
  muted,
}: {
  title: string;
  rows: ReturnType<typeof portalCases>;
  locale: "en" | "ar";
  t: ReturnType<typeof makeT>;
  emptyTitle: string;
  muted?: boolean;
}) {
  return (
    <Card>
      <CardHead title={title} caption={`${rows.length} ${t("common.results")}`} dense />
      <CardBody pad={false} className="px-2 py-2">
        {rows.length ? (
          <TableWrap>
            <thead>
              <tr>
                <TH width="104px">{t("severity.label")}</TH>
                <TH>{t("cases.identifier")}</TH>
                <TH width="168px">{t("abuse.label")}</TH>
                <TH width="142px">{t("state.label")}</TH>
                <TH width="96px" align="end">
                  {t("cases.detected")}
                </TH>
                <TH width="86px" align="end">
                  {t("cases.lastSeen")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="transition-colors hover:bg-surface-2">
                  <TD>
                    <SeverityChip
                      severity={c.severity}
                      label={t(`severity.${c.severity}`)}
                      size="sm"
                    />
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
                    </Link>
                  </TD>
                  <TD>
                    <span className="text-[12px] text-ink-2">{t(`abuse.${c.abuseType}`)}</span>
                  </TD>
                  <TD>
                    <StateChip state={c.state} label={t(`state.${c.state}`)} />
                  </TD>
                  <TD align="end">
                    <span className="num text-[11.5px] text-ink-2">
                      {fmtDate(c.firstDetected, locale)}
                    </span>
                  </TD>
                  <TD align="end">
                    <span className="num text-[12px] text-ink-3">{age(c.lastSeen)}</span>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        ) : (
          <EmptyState title={emptyTitle} />
        )}
      </CardBody>
    </Card>
  );
}
