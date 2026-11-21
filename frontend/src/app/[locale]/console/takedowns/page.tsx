import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { listTakedowns, listTenants, takedownPipeline } from "@/lib/data";
import { CURRENT_USER } from "@/lib/mock/tenants";
import { age, fmtNum, sevHex } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  EmptyState,
  Identifier,
  Meter,
  Note,
  SectionHead,
  SeverityChip,
  StatTile,
  TD,
  TH,
  TableWrap,
  TenantMark,
  cn,
} from "@/components/ui/primitives";
import { PipelineBar } from "@/components/domain/charts";

/* Takedown pipeline.
 *
 * The pipeline bar at the top answers "where is the work stuck?" — which in
 * practice is either our approval queue or the provider's inbox, and the
 * two have very different remedies. */

/* Pipeline-state colours, split into fill and ink for the same reason the
 * severity ramp is: a value chosen to read as a 3:1 chart segment does not
 * hold 4.5:1 as label text. `under_review` is the one that proves it — the
 * amber fill is 2.2:1 and would be unreadable as a word. */
const STATE_FILL: Record<string, string> = {
  drafted: "#bdb7a9",
  pending_approval: "#1c5fa8",
  submitted: "#2d6db0",
  under_review: "#d9a520",
  removed: "#1f6b33",
  rejected: "#93211a",
};

const STATE_INK: Record<string, string> = {
  drafted: "#5f5a50",
  pending_approval: "#103a69",
  submitted: "#235789",
  under_review: "#7d5c08",
  removed: "#1b5c2b",
  rejected: "#731a14",
};

export default async function TakedownsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const rows = listTakedowns();
  const pipeline = takedownPipeline();
  const tenants = listTenants();

  const submitted = rows.filter((r) =>
    ["submitted", "acknowledged", "under_review"].includes(r.takedown.state),
  );
  const removed = rows.filter((r) => r.takedown.state === "removed");
  const pending = rows.filter((r) => r.takedown.state === "pending_approval");

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("takedowns.title")} caption={t("takedowns.subtitle")} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,340px)]">
        <Card>
          <CardHead title={t("takedowns.pipeline")} dense />
          <CardBody className="px-5 py-4">
            <PipelineBar
              locale={locale}
              stages={pipeline.map((s) => ({
                label: t(`state.${s.state === "drafted" ? "takedown_drafted" : s.state === "removed" ? "resolved_removed" : s.state === "rejected" ? "resolved_rejected" : s.state}`),
                count: s.count,
                color: STATE_FILL[s.state] ?? "#bdb7a9",
              }))}
            />
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("takedowns.quotaUsed")} dense />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            {tenants
              .filter((x) => x.takedownsAllowed != null)
              .map((x) => {
                const pct = x.takedownsUsed / (x.takedownsAllowed ?? 1);
                return (
                  <div key={x.id} className="flex flex-col gap-1.5">
                    <div className="flex items-center gap-2">
                      <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                      <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink">
                        {locale === "ar" ? x.nameAr : x.name}
                      </span>
                      <span className="num shrink-0 text-[12px] text-ink-2">
                        {fmtNum(x.takedownsUsed, locale)} / {fmtNum(x.takedownsAllowed!, locale)}
                      </span>
                    </div>
                    <Meter
                      value={x.takedownsUsed}
                      max={x.takedownsAllowed!}
                      tone={pct > 0.85 ? "crit" : pct > 0.6 ? "med" : "accent"}
                    />
                  </div>
                );
              })}
            <Note>{t("takedowns.quotaNote")}</Note>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardBody className="grid grid-cols-1 gap-x-8 gap-y-6 px-5 py-5 sm:grid-cols-3">
          <StatTile
            caption={t("review.groups.approvals")}
            value={fmtNum(pending.length, locale)}
            tone={pending.length ? "accent" : "ink"}
          />
          <StatTile
            caption={t("takedowns.awaitingProvider")}
            value={fmtNum(submitted.length, locale)}
            hint={t("takedowns.reVerifyNote")}
          />
          <StatTile
            caption={t("state.resolved_removed")}
            value={fmtNum(removed.length, locale)}
            tone="ok"
          />
        </CardBody>
      </Card>

      <Card>
        <CardHead title={t("takedowns.title")} caption={`${rows.length} ${t("common.results")}`} dense />
        <CardBody pad={false} className="px-2 py-2">
          {rows.length ? (
            <TableWrap>
              <thead>
                <tr>
                  <TH width="92px">{t("severity.label")}</TH>
                  <TH>{t("cases.identifier")}</TH>
                  <TH width="188px">{t("caseDetail.provider")}</TH>
                  <TH width="128px">{t("state.label")}</TH>
                  <TH width="124px">{t("caseDetail.actor")}</TH>
                  <TH width="76px" align="end">
                    {t("takedowns.daysOpen")}
                  </TH>
                  <TH width="104px" align="end" />
                </tr>
              </thead>
              <tbody>
                {rows.map(({ case: c, takedown: td }) => {
                  const tenant = tenants.find((x) => x.id === c.tenantId)!;
                  const isOwn = td.draftedBy === CURRENT_USER.name;
                  return (
                    <tr key={td.id} className="row-hover">
                      <TD>
                        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
                      </TD>
                      <TD>
                        <Link href={`/${locale}/console/cases/${c.id}`} className="group flex flex-col gap-0.5">
                          <span className="group-hover:underline">
                            <Identifier value={c.identifier} confusable={c.confusable} />
                          </span>
                          <span className="flex items-center gap-1.5 text-[11px] text-ink-3">
                            <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                            {tenant.shortName}
                            {td.sandbox ? (
                              <span className="rounded-[2px] border border-med/40 bg-med-soft px-1 py-px text-[9.5px] font-bold uppercase tracking-wider text-med-ink">
                                {t("takedowns.sandbox")}
                              </span>
                            ) : null}
                          </span>
                        </Link>
                      </TD>
                      <TD>
                        <span className="block truncate text-[12.5px] text-ink">{td.provider}</span>
                        <span className="ident block truncate text-[10.5px] text-ink-3">
                          {td.playbook}
                        </span>
                      </TD>
                      <TD>
                        <span
                          className="inline-flex items-center gap-1.5 text-[12px] font-medium"
                          style={{ color: STATE_INK[td.state] ?? undefined }}
                        >
                          <span
                            aria-hidden
                            className="marked inline-block size-2 shrink-0 rounded-[1px]"
                            style={{
                              backgroundColor: STATE_FILL[td.state] ?? sevHex.informational,
                              ["--ring" as string]: STATE_INK[td.state] ?? "rgba(21,20,15,0.2)",
                            }}
                          />
                          {t(`state.${td.state === "drafted" ? "takedown_drafted" : td.state === "removed" ? "resolved_removed" : td.state === "rejected" ? "resolved_rejected" : td.state === "approved" || td.state === "acknowledged" ? "submitted" : td.state}`)}
                        </span>
                      </TD>
                      <TD>
                        <span className="block truncate text-[12px] text-ink-2">{td.draftedBy}</span>
                        {td.approvedBy ? (
                          <span className="block truncate text-[10.5px] text-ink-3">
                            ✓ {td.approvedBy}
                          </span>
                        ) : null}
                      </TD>
                      <TD align="end">
                        <span className="num text-[12px] text-ink-2">
                          {td.daysOpen != null ? fmtNum(td.daysOpen, locale) : age(td.draftedAt)}
                        </span>
                      </TD>
                      <TD align="end">
                        {td.state === "pending_approval" ? (
                          <Button
                            variant="primary"
                            size="sm"
                            disabled={isOwn}
                            title={isOwn ? t("review.cannotApproveOwn") : undefined}
                          >
                            {t("review.approve")}
                          </Button>
                        ) : (
                          <Link
                            href={`/${locale}/console/cases/${c.id}`}
                            className="text-[12px] font-medium text-accent hover:underline"
                          >
                            {t("common.viewCase")}
                          </Link>
                        )}
                      </TD>
                    </tr>
                  );
                })}
              </tbody>
            </TableWrap>
          ) : (
            <EmptyState title={t("common.noResults")} hint={t("common.noResultsHint")} />
          )}
        </CardBody>
      </Card>

      <Note tone="accent">{t("takedowns.sandboxNote")}</Note>
    </div>
  );
}
