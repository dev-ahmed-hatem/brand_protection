import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT, type Locale } from "@/i18n";
import { listTenants, reviewQueue } from "@/lib/data";
import { CURRENT_USER } from "@/lib/mock/tenants";
import { age, fmtDateTime, fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  EmptyState,
  Identifier,
  Meter,
  Note,
  Num,
  SectionHead,
  SeverityChip,
  StateChip,
  TenantMark,
  cn,
} from "@/components/ui/primitives";

/* The review queue (FR-CASE-10).
 *
 * The organising idea: one screen listing everything that will not move
 * without a person, grouped by the kind of decision required and ordered by
 * urgency within each group. The hold timer is shown as remaining time, and
 * an expired hold says plainly that nothing has happened — because under the
 * default policy, nothing has. */

export default async function ReviewPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const q = reviewQueue();
  const tenants = listTenants();
  const tenantOf = (id: string) => tenants.find((x) => x.id === id)!;

  if (q.total === 0) {
    return (
      <div className="flex flex-col gap-5">
        <SectionHead title={t("review.title")} caption={t("review.subtitle")} />
        <Card>
          <EmptyState title={t("review.allClear")} hint={t("review.allClearHint")} />
        </Card>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <SectionHead
        title={t("review.title")}
        caption={t("review.subtitle")}
        trailing={
          <span className="flex items-baseline gap-1.5">
            <span className="num text-[22px] font-medium leading-none text-crit-ink">
              {fmtNum(q.total, locale)}
            </span>
            <span className="label">{t("dashboard.awaitingDecision")}</span>
          </span>
        }
      />

      {/* ── Escalations ─────────────────────────────────────────────────── */}
      {q.escalations.length ? (
        <section className="flex flex-col gap-3">
          <GroupHead
            title={t("review.groups.escalations")}
            hint={t("review.groups.escalationsHint")}
            count={q.escalations.length}
            locale={locale}
          />
          <div className="flex flex-col gap-4">
            {q.escalations.map((e) => {
              const tenant = tenantOf(e.tenantId);
              const expired = e.remainingMinutes <= 0;
              const elapsed = e.holdMinutes - Math.max(0, e.remainingMinutes);
              return (
                <Card
                  key={e.id}
                  className={cn(expired ? "border-crit/35" : "border-med/40")}
                >
                  <CardBody className="flex flex-col gap-4 px-5 py-4">
                    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
                      <div className="flex min-w-0 flex-col gap-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="text-[12.5px] font-medium text-ink">
                            {locale === "ar" ? tenant.nameAr : tenant.name}
                          </span>
                          <Link
                            href={`/${locale}/console/cases/${e.caseId}`}
                            className="ident text-[11.5px] text-accent hover:underline"
                          >
                            {e.caseId}
                          </Link>
                        </div>
                        <p className="label">{t("review.proposedAction")}</p>
                        <p className="max-w-[72ch] text-[13.5px] leading-relaxed text-ink">
                          {locale === "ar" ? e.proposedActionAr : e.proposedAction}
                        </p>
                      </div>

                      {/* Hold timer. Remaining time, not elapsed — the
                          question is "how long do I have", not "how long
                          has it been". */}
                      <div className="flex w-full shrink-0 flex-col gap-1.5 sm:w-[188px]">
                        <span className="label">
                          {expired ? t("review.expired") : t("review.holdRemaining")}
                        </span>
                        {expired ? (
                          <p className="text-[13px] font-medium leading-snug text-crit-ink">
                            {t("admin.holdIndefinitely")}
                          </p>
                        ) : (
                          <p className="flex items-baseline gap-1 text-med-ink">
                            <Num className="text-[22px] font-medium leading-none">
                              {fmtNum(e.remainingMinutes, locale)}
                            </Num>
                            <span className="text-[13px] font-normal text-ink-3">
                              {locale === "ar" ? "دقيقة" : "min"}
                            </span>
                          </p>
                        )}
                        <Meter
                          value={Math.min(elapsed, e.holdMinutes)}
                          max={e.holdMinutes}
                          tone={expired ? "crit" : "med"}
                        />
                        <span className="flex flex-wrap items-center gap-x-1.5 text-[11px] text-ink-3">
                          <span>
                            {t("admin.holdTimer")}:{" "}
                            <Num>
                              {fmtNum(e.holdMinutes, locale)}{" "}
                              {locale === "ar" ? "د" : "min"}
                            </Num>
                          </span>
                          <span aria-hidden>·</span>
                          <Num>{fmtDateTime(e.raisedAt, locale)}</Num>
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t border-border pt-3.5">
                      <div className="flex min-w-0 flex-col gap-1">
                        <span className="label">{t("admin.contacts")}</span>
                        <span className="ident text-[11.5px] text-ink-2">
                          {e.notified.join(", ")}
                        </span>
                        {e.secondaryNotified ? (
                          <span className="text-[11.5px] text-med-ink">
                            {t("review.groups.escalationsHint")}
                          </span>
                        ) : null}
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <Button variant="primary" size="sm">
                          {t("review.approve")}
                        </Button>
                        <Button size="sm">{t("review.modify")}</Button>
                        <Button variant="danger" size="sm">
                          {t("review.cancelAction")}
                        </Button>
                      </div>
                    </div>

                    <Note tone={expired ? "warn" : "neutral"}>{t("admin.timeoutWarning")}</Note>
                  </CardBody>
                </Card>
              );
            })}
          </div>
        </section>
      ) : null}

      {/* ── Pending approvals ───────────────────────────────────────────── */}
      {q.approvals.length ? (
        <section className="flex flex-col gap-3">
          <GroupHead
            title={t("review.groups.approvals")}
            hint={t("review.groups.approvalsHint")}
            count={q.approvals.length}
            locale={locale}
          />
          <Card>
            <CardBody className="flex flex-col gap-0 px-5 py-1">
              {q.approvals.map((c) => {
                const isOwn = c.takedown?.draftedBy === CURRENT_USER.name;
                const tenant = tenantOf(c.tenantId);
                return (
                  <div
                    key={c.id}
                    className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-border py-3.5 last:border-0"
                  >
                    <div className="flex min-w-0 flex-col gap-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <Link
                          href={`/${locale}/console/cases/${c.id}`}
                          className="hover:underline"
                        >
                          <Identifier value={c.identifier} confusable={c.confusable} />
                        </Link>
                      </div>
                      <p className="flex flex-wrap items-center gap-x-1.5 text-[12px] text-ink-3">
                        <span>{c.takedown?.provider}</span>
                        <span aria-hidden>·</span>
                        <span>
                          {t("caseDetail.actor")}: {c.takedown?.draftedBy}
                        </span>
                        <span aria-hidden>·</span>
                        <Num>{age(c.takedown!.draftedAt)}</Num>
                      </p>
                    </div>

                    <div className="flex shrink-0 flex-col items-end gap-1">
                      <div className="flex gap-1.5">
                        <Button
                          variant="primary"
                          size="sm"
                          disabled={isOwn}
                          title={isOwn ? t("review.cannotApproveOwn") : undefined}
                        >
                          {t("review.approve")}
                        </Button>
                        <Button variant="danger" size="sm">
                          {t("review.reject")}
                        </Button>
                      </div>
                      {isOwn ? (
                        <span className="text-[11px] font-medium text-crit-ink">
                          {t("review.authoredByYou")}
                        </span>
                      ) : null}
                    </div>
                  </div>
                );
              })}
            </CardBody>
          </Card>
        </section>
      ) : null}

      {/* ── Ambiguous replies ───────────────────────────────────────────── */}
      {q.ambiguous.length ? (
        <section className="flex flex-col gap-3">
          <GroupHead
            title={t("review.groups.ambiguous")}
            hint={t("review.groups.ambiguousHint")}
            count={q.ambiguous.length}
            locale={locale}
          />
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {q.ambiguous.map((r) => (
              <Card key={r.id}>
                <CardHead
                  title={r.subject}
                  caption={`${r.from} · ${fmtDateTime(r.receivedAt, locale)}`}
                  dense
                />
                <CardBody className="flex flex-col gap-3 px-4 py-3.5">
                  {/* Inbound provider text — quoted, never acted on. */}
                  <blockquote className="border-s-2 border-s-border-strong ps-3 text-[12.5px] italic leading-relaxed text-ink-2">
                    {locale === "ar" ? r.excerptAr : r.excerpt}
                  </blockquote>
                  <Note tone="warn">{locale === "ar" ? r.reasonAr : r.reason}</Note>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                    <Link
                      href={`/${locale}/console/cases/${r.caseId}`}
                      className="text-[12.5px] font-medium text-accent hover:underline"
                    >
                      {t("common.viewCase")}
                    </Link>
                    <div className="flex gap-1.5">
                      <Button size="sm">{t("caseDetail.addComment")}</Button>
                      <Button variant="primary" size="sm">
                        {t("review.modify")}
                      </Button>
                    </div>
                  </div>
                </CardBody>
              </Card>
            ))}
          </div>
        </section>
      ) : null}

      {/* ── Stale cases ─────────────────────────────────────────────────── */}
      {q.stale.length ? (
        <section className="flex flex-col gap-3">
          <GroupHead
            title={t("review.groups.stale")}
            hint={t("review.groups.staleHint")}
            count={q.stale.length}
            locale={locale}
          />
          <Card>
            <CardBody className="flex flex-col px-5 py-1">
              {q.stale.slice(0, 8).map((c) => {
                const tenant = tenantOf(c.tenantId);
                return (
                  <Link
                    key={c.id}
                    href={`/${locale}/console/cases/${c.id}`}
                    className="group flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border py-2.5 last:border-0"
                  >
                    <SeverityChip severity={c.severity} label={t(`severity.${c.severity}`)} size="sm" />
                    <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                    <span className="ident min-w-0 flex-1 truncate text-[12.5px] text-ink group-hover:underline">
                      {c.identifier}
                    </span>
                    <StateChip state={c.state} label={t(`state.${c.state}`)} />
                    <span className="num shrink-0 text-[12px] text-ink-3">{age(c.lastSeen)}</span>
                  </Link>
                );
              })}
              {q.stale.length > 8 ? (
                <Link
                  href={`/${locale}/console/cases?open=1&sort=lastSeen`}
                  className="flex items-center gap-1.5 py-3 text-[12.5px] font-medium text-accent hover:underline"
                >
                  <Num>{fmtNum(q.stale.length - 8, locale)}</Num>
                  <span>
                    {t("common.more")} — {t("common.viewAll")}
                  </span>
                </Link>
              ) : null}
            </CardBody>
          </Card>
        </section>
      ) : null}
    </div>
  );
}

function GroupHead({
  title,
  hint,
  count,
  locale,
}: {
  title: string;
  hint: string;
  count: number;
  locale: Locale;
}) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-border-strong pb-2">
      <h2 className="display text-[15px]">{title}</h2>
      <span className="num rounded-full bg-inset px-1.5 text-[11px] font-semibold leading-[17px] text-ink-2">
        {fmtNum(count, locale)}
      </span>
      <p className="w-full text-[12.5px] text-ink-3 sm:w-auto">{hint}</p>
    </div>
  );
}
