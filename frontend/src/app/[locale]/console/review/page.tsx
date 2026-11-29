import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT, type Locale } from "@/i18n";
import { currentPrincipal, listTenants, reviewQueue } from "@/lib/data";
import { age, fmtDateTime, fmtNum, fsi } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  EmptyState,
  Identifier,
  Meter,
  Note,
  Num,
  SectionHead,
  SeverityChip,
  StateChip,
  TenantMark,
} from "@/components/ui/primitives";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  EscalationDecisionPanel,
  InterpretReplyPanel,
  RejectDraftPanel,
} from "@/components/domain/actions";
import {
  approveTakedownAction,
  decideEscalationAction,
  submitTakedownAction,
} from "@/lib/caseActions";
import { errorMessage } from "@/lib/formResult";

/* The review queue (FR-CASE-10).
 *
 * The organising idea: one screen listing everything that will not move
 * without a person, grouped by the kind of decision required and ordered by
 * urgency within each group. The hold timer is shown as remaining time, and
 * an expired hold says plainly that nothing has happened — because under the
 * default policy, nothing has. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function ReviewPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* Which decision is open, on which row, and the refusal from the last
     attempt at it. This queue has many rows and each can hold an open panel,
     so `act` alone is not enough — `id` names the subject. */
  searchParams: Promise<{
    act?: string;
    id?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const query = await searchParams;
  const q = await reviewQueue();
  const tenants = await listTenants();
  const me = (await currentPrincipal()).user;
  const tenantOf = (id: string) => tenants.find((x) => x.id === id)!;

  const back = `/${locale}/console/review`;
  const error = errorMessage(locale, query, t("actions.failed"));
  /* True when the open panel — or the refusal — belongs to this row. */
  const open = (act: string, rowId: string) =>
    query.act === act && query.id === rowId;
  const rowError = (rowId: string) => (query.id === rowId ? error : undefined);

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
            <span className="num text-head font-medium leading-none text-crit-ink">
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
                          <span className="text-body font-medium text-ink">
                            {locale === "ar" ? tenant.nameAr : tenant.name}
                          </span>
                          <Link
                            href={`/${locale}/console/cases/${e.caseId}`}
                            className="ident text-meta text-accent hover:underline"
                          >
                            {e.caseId}
                          </Link>
                        </div>
                        <p className="label">{t("review.proposedAction")}</p>
                        <p className="max-w-[72ch] text-ui leading-relaxed text-ink">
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
                          <p className="text-ui font-medium leading-snug text-crit-ink">
                            {t("admin.holdIndefinitely")}
                          </p>
                        ) : (
                          <p className="flex items-baseline gap-1 text-med-ink">
                            <Num className="text-head font-medium leading-none">
                              {fmtNum(e.remainingMinutes, locale)}
                            </Num>
                            <span className="text-ui font-normal text-ink-3">
                              {locale === "ar" ? "دقيقة" : "min"}
                            </span>
                          </p>
                        )}
                        <Meter
                          value={Math.min(elapsed, e.holdMinutes)}
                          max={e.holdMinutes}
                          tone={expired ? "crit" : "med"}
                        />
                        <span className="flex flex-wrap items-center gap-x-1.5 text-meta text-ink-3">
                          <span>
                            {t("admin.holdTimer")}:{" "}
                            <Num>
                              {fmtNum(e.holdMinutes, locale)}{" "}
                              {locale === "ar" ? "د" : "min"}
                            </Num>
                          </span>
                          <span aria-hidden>·</span>
                          <DateText>{fmtDateTime(e.raisedAt, locale)}</DateText>
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-t border-border pt-3.5">
                      <div className="flex min-w-0 flex-col gap-1">
                        <span className="label">{t("admin.contacts")}</span>
                        <span className="ident text-meta text-ink-2">
                          {e.notified.join(", ")}
                        </span>
                        {e.secondaryNotified ? (
                          <span className="text-meta text-med-ink">
                            {t("review.groups.escalationsHint")}
                          </span>
                        ) : null}
                      </div>
                      {/* Approving the action as proposed needs no words, so
                          it is one click. The other two do: "proceed with
                          changes" is only a decision once it says what
                          changed, and cancelling a proposed action against a
                          live site should say why. Both open the panel below
                          on the outcome they name. */}
                      <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                        <ActionButton
                          action={decideEscalationAction}
                          fields={{ escalationId: e.id, outcome: "approved" }}
                          locale={locale}
                          back={back}
                          label={t("review.approve")}
                          variant="primary"
                        />
                        <ActionLink href={`${back}?act=escalate-modified&id=${e.id}`}>
                          {t("review.modify")}
                        </ActionLink>
                        <ActionLink
                          href={`${back}?act=escalate-cancelled&id=${e.id}`}
                          variant="danger"
                        >
                          {t("review.cancelAction")}
                        </ActionLink>
                      </div>
                    </div>

                    {open("escalate-modified", e.id) ||
                    open("escalate-cancelled", e.id) ||
                    open("escalate-approved", e.id) ? (
                      <EscalationDecisionPanel
                        escalationId={e.id}
                        holdMinutes={e.holdMinutes}
                        proposedAction={
                          locale === "ar" ? e.proposedActionAr : e.proposedAction
                        }
                        outcome={
                          query.act === "escalate-cancelled"
                            ? "cancelled"
                            : query.act === "escalate-approved"
                              ? "approved"
                              : "modified"
                        }
                        t={t}
                        locale={locale}
                        back={back}
                        closeHref={back}
                        error={rowError(e.id)}
                      />
                    ) : null}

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
                /* Whether this reviewer may approve this draft is the
                   server's answer rather than a name comparison here: it
                   folds in the role, four-eyes where the tenant requires it,
                   and the last editor as well as the drafter. The name
                   comparison is only used to say *why*. */
                const canApprove = c.takedown?.canApprove ?? false;
                const isOwn = c.takedown?.draftedBy === me.name;
                /* A case stays in `pending_approval` from the moment a draft
                   is raised until it is dispatched, so this group contains
                   two different outstanding actions. A row whose draft is
                   already approved is waiting to be submitted, and offering
                   "Approve" there — disabled, with a four-eyes note — would
                   describe a decision nobody is being asked for. */
                const awaitingSubmission = c.takedown?.state === "approved";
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
                      <p className="flex flex-wrap items-center gap-x-1.5 text-body text-ink-3">
                        <span>{c.takedown?.provider}</span>
                        <span aria-hidden>·</span>
                        <span>
                          {t("caseDetail.actor")}: {c.takedown?.draftedBy}
                        </span>
                        <span aria-hidden>·</span>
                        {c.takedown ? <Num>{age(c.takedown.draftedAt)}</Num> : null}
                      </p>
                    </div>

                    <div className="flex shrink-0 flex-col items-end gap-1">
                      {awaitingSubmission ? (
                        <ActionButton
                          action={submitTakedownAction}
                          fields={{ takedownId: c.takedown!.id }}
                          locale={locale}
                          back={back}
                          label={t("review.submitDraft")}
                          variant="primary"
                          title={t("actions.submitHint")}
                        />
                      ) : (
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          <ActionButton
                            action={approveTakedownAction}
                            fields={{ takedownId: c.takedown!.id }}
                            locale={locale}
                            back={back}
                            label={t("review.approve")}
                            variant="primary"
                            disabled={!canApprove}
                            title={canApprove ? undefined : t("review.cannotApproveOwn")}
                          />
                          <ActionLink
                            href={`${back}?act=reject&id=${c.takedown!.id}`}
                            variant="danger"
                          >
                            {t("review.reject")}
                          </ActionLink>
                        </div>
                      )}
                      {awaitingSubmission ? (
                        <span className="text-meta text-ink-3">
                          {t("review.awaitingSubmission")}
                        </span>
                      ) : null}
                      {!canApprove && !awaitingSubmission ? (
                        <span className="text-meta font-medium text-crit-ink">
                          {t(isOwn ? "review.authoredByYou" : "review.cannotApproveOwn")}
                        </span>
                      ) : null}
                    </div>

                    {/* Full width beneath its own row: a reason field squeezed
                        into the right-hand column of a list row is a reason
                        field nobody writes a sentence in. */}
                    {c.takedown && open("reject", c.takedown.id) ? (
                      <div className="w-full">
                        <RejectDraftPanel
                          takedown={c.takedown}
                          t={t}
                          locale={locale}
                          back={back}
                          closeHref={back}
                          error={rowError(c.takedown.id)}
                        />
                      </div>
                    ) : null}

                    {c.takedown &&
                    error &&
                    query.id === c.takedown.id &&
                    query.act !== "reject" ? (
                      <div className="w-full">
                        <Note tone="bad">{error}</Note>
                      </div>
                    ) : null}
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
                  caption={`${r.from} · ${fsi(fmtDateTime(r.receivedAt, locale))}`}
                  dense
                />
                <CardBody className="flex flex-col gap-3 px-4 py-3.5">
                  {/* Inbound provider text — quoted, never acted on. */}
                  <blockquote className="border-s-2 border-s-border-strong ps-3 text-body italic leading-relaxed text-ink-2">
                    {locale === "ar" ? r.excerptAr : r.excerpt}
                  </blockquote>
                  <Note tone="warn">{locale === "ar" ? r.reasonAr : r.reason}</Note>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                    <Link
                      href={`/${locale}/console/cases/${r.caseId}`}
                      className="text-body font-medium text-accent hover:underline"
                    >
                      {t("common.viewCase")}
                    </Link>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <ActionLink
                        href={`/${locale}/console/cases/${r.caseId}?act=comment`}
                      >
                        {t("caseDetail.addComment")}
                      </ActionLink>
                      <ActionLink
                        href={`${back}?act=interpret&id=${r.id}`}
                        variant="primary"
                      >
                        {t("actions.interpretReply")}
                      </ActionLink>
                    </div>
                  </div>

                  {open("interpret", r.id) ? (
                    <InterpretReplyPanel
                      messageId={r.id}
                      subject={r.subject}
                      t={t}
                      locale={locale}
                      back={back}
                      closeHref={back}
                      error={rowError(r.id)}
                    />
                  ) : null}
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
                    <span className="ident min-w-0 flex-1 truncate text-body text-ink group-hover:underline">
                      {c.identifier}
                    </span>
                    <StateChip state={c.state} label={t(`state.${c.state}`)} />
                    <span className="num shrink-0 text-body text-ink-3">{age(c.lastSeen)}</span>
                  </Link>
                );
              })}
              {q.stale.length > 8 ? (
                <Link
                  href={`/${locale}/console/cases?open=1&sort=lastSeen`}
                  className="flex items-center gap-1.5 py-3 text-body font-medium text-accent hover:underline"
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
      <h2 className="display text-title">{title}</h2>
      <span className="num rounded-full bg-inset px-1.5 text-meta font-semibold leading-[17px] text-ink-2">
        {fmtNum(count, locale)}
      </span>
      <p className="w-full text-body text-ink-3 sm:w-auto">{hint}</p>
    </div>
  );
}
