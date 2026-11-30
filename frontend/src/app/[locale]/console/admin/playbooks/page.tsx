import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listPlaybooks, templatePlaceholders } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { makeHref, type RawParams } from "@/lib/tableState";
import { fmtDate, fmtNum, fmtPct, lri } from "@/lib/format";
import type { ProviderPlaybook } from "@/lib/types";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import { PlaybookPanel, RecomputeResult } from "@/components/domain/playbookForms";
import {
  recomputeOutcomesAction,
  setPlaybookActiveAction,
} from "@/lib/playbookActions";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  DateText,
  Meter,
  MilestoneTag,
  Note,
  Num,
  SectionHead,
  StatTile,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
} from "@/components/ui/primitives";
import { IconAlert, IconLock, IconMail, IconPlaybook, IconPlus } from "@/components/chrome/icons";

/* Provider playbooks (FR-ADM-11).
 *
 * This is deliberately not a contact list, and the outcome columns are why.
 * The offshore registrar submits 31 requests in ninety days and gets 9
 * removals at a median of 186 hours; the CDN submits 22 and gets 20 at a
 * median of 9. Those two rows argue for different things — the first for a
 * changed escalation path, the second for keeping what works — and neither
 * argument is available from a screen that only records an address.
 *
 * A removal rate below 50% is marked. Not red-flagged as an error, because
 * a hard provider is not a misconfiguration, but marked, because a playbook
 * nobody revisits is how a tenant spends a year of submissions on a
 * provider that was never going to answer.
 *
 * Brand-seed dependency is shown per playbook: submission is blocked at
 * configuration time for a tenant with no stored authorisation, rather than
 * refused at submit time after an analyst has done all the work.
 *
 * Four things about this screen are worth knowing before changing it.
 *
 * **A playbook with no submissions has no removal rate, and the screen says
 * so rather than computing one.** `removed / submitted` is `NaN` at zero and
 * `NaN < 0.5` is false, so the arithmetic neither failed nor flagged: before
 * the writes were wired every playbook had seeded outcomes and the case never
 * arose. Now the first thing an operator does on this screen produces one, and
 * a brand-new provider reading "NaN%" beside an empty bar would be the first
 * thing they ever saw it do.
 *
 * **Retiring is not deleting, and the row stays.** A playbook holds ninety
 * days of observed outcomes and is referenced by every takedown ever sent
 * through it, so there is no delete — only a stop to being selected for new
 * drafts. Retired rows are dimmed and tagged, and they stay in the submitted
 * and removed totals because those ninety days happened.
 *
 * **"Needs review" counts only live playbooks.** A retired one with a low
 * removal rate is not an outstanding decision; it is a decision already taken.
 *
 * **The outcome figures say when they were written.** Recomputing may leave
 * every number identical, which is an answer — nothing has resolved since the
 * last pass — and indistinguishable from a press that did nothing without a
 * timestamp beside it.
 */

const CHANNEL_ICON = { email: IconMail, api: IconPlaybook, web_form_manual: IconAlert } as const;

/** Below this, a playbook is marked for review. */
const WEAK_RATE = 0.5;

/** The removal rate, or null where there is nothing to divide by.
 *
 *  Null is not zero. A provider that has been asked twenty times and removed
 *  nothing and a provider that has never been asked are both "0 removals",
 *  and only one of them is an argument for changing the escalation path. */
function rateOf(playbook: ProviderPlaybook): number | null {
  return playbook.submitted90d ? playbook.removed90d / playbook.submitted90d : null;
}

function isWeak(playbook: ProviderPlaybook): boolean {
  const rate = rateOf(playbook);
  return rate !== null && rate < WEAK_RATE;
}

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PlaybooksPage({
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

  /* The endpoints behind this screen each call `require('playbook.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("playbook.manage"))) {
    return <NotPermitted capability="playbook.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";
  const base = `/${locale}/console/admin/playbooks`;
  const href = (patch: Record<string, string | number | null | undefined>) =>
    makeHref(base, sp, patch);

  const query = {
    act: typeof sp.act === "string" ? sp.act : undefined,
    id: typeof sp.id === "string" ? sp.id : undefined,
    created: typeof sp.created === "string" ? sp.created : undefined,
    recomputed: typeof sp.recomputed === "string" ? sp.recomputed : undefined,
    error: typeof sp.error === "string" ? sp.error : undefined,
    m: typeof sp.m === "string" ? sp.m : undefined,
    mAr: typeof sp.mAr === "string" ? sp.mAr : undefined,
  };
  const error = errorMessage(locale, query, t("actions.failed"));

  /* Where a form returns to: this view with the panel, the refusal and any
     previous outcome stripped. `safeBack` would strip them anyway — this is
     so the hidden field says what it means. */
  const view = href({
    act: null,
    id: null,
    created: null,
    recomputed: null,
    error: null,
    m: null,
    mAr: null,
  });

  const playbooks = await listPlaybooks();

  const editing =
    query.act === "edit" && query.id
      ? playbooks.find((p) => p.id === query.id)
      : undefined;
  const panelOpen = query.act === "new" || Boolean(editing);

  /* Only fetched when a panel is open. The list is small and the request is
     cheap, but it is a request: the names are needed by the editor and by
     nothing else on the screen. */
  const placeholders = panelOpen ? await templatePlaceholders() : [];

  const live = playbooks.filter((p) => p.isActive);

  /* Over every playbook, retired ones included: those ninety days happened,
     and a total that dropped when a provider was retired would read as
     submissions having been withdrawn. */
  const submitted = playbooks.reduce((s, p) => s + p.submitted90d, 0);
  const removed = playbooks.reduce((s, p) => s + p.removed90d, 0);

  /* Only live ones, because a retired playbook with a low removal rate is a
     decision already taken rather than one outstanding. */
  const needsReview = live.filter(isWeak);
  const weakest = needsReview.reduce<ProviderPlaybook | undefined>(
    (worst, p) => (!worst || rateOf(p)! < rateOf(worst)! ? p : worst),
    undefined,
  );

  /* The oldest figure on the screen, which is the one that decides whether
     any of them can be relied on. */
  const asOf = playbooks
    .map((p) => p.outcomesAsOf)
    .filter((at): at is string => Boolean(at))
    .sort()[0];

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("playbooks.title")}</span>
      </nav>

      <SectionHead
        title={t("playbooks.title")}
        caption={t("playbooks.subtitle")}
        trailing={
          <div className="flex flex-wrap items-center gap-2">
            {/* Writes no configuration: it re-reads the takedown rows and
                replaces the numbers the configuration is judged by. A button
                rather than a panel, because there is nothing to decide. */}
            <ActionButton
              action={recomputeOutcomesAction}
              fields={{}}
              locale={locale}
              back={view}
              label={t("playbooks.recompute")}
              title={lri(t("playbooks.recomputeHint"))}
            />
            <ActionLink href={href({ act: "new", id: null })} variant="primary">
              <IconPlus className="size-4" />
              {t("playbooks.newPlaybook")}
            </ActionLink>
          </div>
        }
      />

      {query.recomputed ? (
        <RecomputeResult
          count={Number(query.recomputed)}
          t={t}
          locale={locale}
          base={view}
        />
      ) : null}

      {/* A refusal from a one-press control has no panel to reopen into, so
          it is stated here. The panel renders its own. */}
      {error && !panelOpen ? <Note tone="bad">{error}</Note> : null}

      {panelOpen ? (
        <PlaybookPanel
          playbook={editing}
          placeholders={placeholders}
          t={t}
          locale={locale}
          back={view}
          closeHref={view}
          error={error}
        />
      ) : null}

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile caption={t("playbooks.submitted")} value={fmtNum(submitted, locale)} />
          <StatTile
            caption={t("playbooks.removed")}
            value={fmtNum(removed, locale)}
            tone="ok"
          />
          <StatTile
            caption={t("playbooks.removalRate")}
            value={submitted ? fmtPct(removed / submitted, locale) : "—"}
            hint={
              asOf
                ? t("playbooks.asOf", { at: fmtDate(asOf, locale) })
                : t("playbooks.neverComputed")
            }
          />
          <StatTile
            caption={t("playbooks.needsReview")}
            value={fmtNum(needsReview.length, locale)}
            hint={weakest ? (ar ? weakest.providerAr : weakest.provider) : undefined}
            tone={needsReview.length ? "crit" : "ink"}
          />
        </CardBody>
      </Card>

      {/* ── Outcomes table ─────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("playbooks.outcomes")}
          caption={t("playbooks.outcomesHint")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1060px">
            <thead>
              <tr>
                <TH>{t("playbooks.provider")}</TH>
                <TH width="150px">{t("caseDetail.channel")}</TH>
                <TH width="104px" align="end">
                  {t("playbooks.submitted")}
                </TH>
                <TH width="104px" align="end">
                  {t("playbooks.removed")}
                </TH>
                <TH width="180px">{t("playbooks.removalRate")}</TH>
                <TH width="128px" align="end">
                  {t("playbooks.medianTime")}
                </TH>
                <TH width="140px" className="hidden lg:table-cell">
                  {t("playbooks.escalateAfter")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {playbooks.map((p) => {
                const rate = rateOf(p);
                const weak = isWeak(p);
                const Channel = CHANNEL_ICON[p.channel];
                return (
                  <TR key={p.id}>
                    <TD>
                      <span
                        className={cn(
                          "flex min-w-0 flex-col gap-0.5",
                          !p.isActive && "opacity-55",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <Link
                            href={href({ act: "edit", id: p.id })}
                            className="truncate text-ui font-medium text-ink hover:text-accent-text hover:underline"
                          >
                            {ar ? p.providerAr : p.provider}
                          </Link>
                          {p.isActive ? null : (
                            <Tag tone="neutral">{t("playbooks.retired")}</Tag>
                          )}
                        </span>
                        <span className="truncate text-meta text-ink-3">
                          {t(`playbooks.kinds.${p.kind}`)}
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <Channel className="size-3.5 shrink-0 text-ink-3" />
                        <span className="truncate text-body text-ink-2">
                          {t(`playbooks.channels.${p.channel}`)}
                        </span>
                      </span>
                    </TD>
                    <TD align="end">
                      <Num className="text-body text-ink-2">{fmtNum(p.submitted90d, locale)}</Num>
                    </TD>
                    <TD align="end">
                      <Num className="text-body font-medium text-ink">
                        {fmtNum(p.removed90d, locale)}
                      </Num>
                    </TD>
                    <TD>
                      {/* Nothing submitted is not a rate of zero: the
                          difference between "asked twenty times, removed
                          nothing" and "never asked" is the whole argument
                          this column exists to make. */}
                      {rate === null ? (
                        <span className="text-body text-ink-3">
                          {t("playbooks.noSubmissions")}
                        </span>
                      ) : (
                        <span className="flex flex-col gap-1">
                          <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                            <Num
                              className={cn(
                                "text-body font-medium",
                                weak ? "text-crit-ink" : "text-ok-ink",
                              )}
                            >
                              {fmtPct(rate, locale)}
                            </Num>
                            {weak ? <Tag tone="bad">{t("playbooks.needsReview")}</Tag> : null}
                          </span>
                          <Meter
                            value={p.removed90d}
                            max={p.submitted90d}
                            tone={weak ? "crit" : "ok"}
                            label={t("playbooks.removalRate")}
                          />
                        </span>
                      )}
                    </TD>
                    <TD align="end">
                      <Num
                        className={cn(
                          "text-body",
                          p.medianHours > 120 ? "font-medium text-med-ink" : "text-ink-2",
                        )}
                      >
                        {p.submitted90d ? `${fmtNum(p.medianHours, locale)}h` : "—"}
                      </Num>
                    </TD>
                    <TD className="hidden lg:table-cell">
                      <Num className="text-body text-ink-2">
                        {fmtNum(p.escalateAfterDays, locale)} {ar ? "يوم" : "days"}
                      </Num>
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {/* ── Playbook detail cards ──────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {playbooks.map((p) => {
          const weak = isWeak(p);
          const isNew = query.created === p.id;
          return (
            <Card key={p.id} className={cn(isNew && "border-accent-border")}>
              <CardHead
                dense
                title={
                  <span className="flex min-w-0 items-center gap-2">
                    <IconPlaybook className="size-[18px] shrink-0 text-ink-3" />
                    <span className="min-w-0 truncate">{ar ? p.providerAr : p.provider}</span>
                  </span>
                }
                trailing={
                  <div className="flex flex-wrap items-center gap-1.5">
                    {p.isActive ? null : (
                      <Tag tone="neutral">{t("playbooks.retired")}</Tag>
                    )}
                    <Tag>{t(`playbooks.kinds.${p.kind}`)}</Tag>
                    <Tag tone="accent">{t(`playbooks.channels.${p.channel}`)}</Tag>
                    <MilestoneTag milestone="M3" />
                  </div>
                }
              />
              <CardBody
                className={cn(
                  "flex flex-col gap-3.5 px-5 py-4",
                  !p.isActive && "opacity-75",
                )}
              >
                {isNew ? <Note tone="good">{t("playbooks.createdNote")}</Note> : null}
                {p.isActive ? null : <Note tone="neutral">{t("playbooks.retiredHint")}</Note>}

                <div className="flex flex-col gap-1">
                  <span className="label">{t("playbooks.destination")}</span>
                  {/* Not a mailto link. Nothing on an operator screen should
                      open a mail client with a provider's abuse desk
                      pre-filled and no case pack attached. */}
                  <span className="ident break-all text-body text-ink-2" dir="ltr">
                    {p.destination}
                  </span>
                </div>

                <div className="flex flex-col gap-1.5">
                  <span className="label">{t("playbooks.appliesTo")}</span>
                  {/* "Any" is shown as the one thing it is, not as eleven
                      tags. The read expands an empty selection to the whole
                      vocabulary so that a reader sees what will match, and
                      eleven tags is the right answer to a different
                      question. */}
                  {p.appliesToAll ? (
                    <span className="text-body text-ink-2">{t("playbooks.anyAbuseType")}</span>
                  ) : (
                    <ul className="flex flex-wrap gap-1.5">
                      {p.appliesTo.map((a) => (
                        <li key={a}>
                          <Tag>{t(`abuse.${a}`)}</Tag>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="flex flex-col gap-1">
                  <span className="label">
                    {t("playbooks.escalationPath")} ·{" "}
                    <Num>
                      {t("playbooks.escalateAfter")} {fmtNum(p.escalateAfterDays, locale)}
                      {ar ? " يوم" : " days"}
                    </Num>
                  </span>
                  <p
                    className={cn(
                      "max-w-[70ch] rounded-e-sm border-s-2 px-2.5 py-1.5 text-body leading-relaxed",
                      weak
                        ? "border-s-crit bg-crit-subtle/60 text-ink-2"
                        : "border-s-border-strong bg-sunken/60 text-ink-2",
                    )}
                  >
                    {/* Empty until somebody writes one, and an escalation
                        path is the field a weak removal rate is an argument
                        for changing — so say it is missing rather than
                        rendering an empty box. */}
                    {(ar ? p.escalationPathAr : p.escalationPath) ||
                      t("playbooks.noEscalationPath")}
                  </p>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border-subtle pt-3">
                  <span className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-meta text-ink-3">
                    <span className="flex items-center gap-1.5">
                      <span className="label">{t("playbooks.correspondenceLanguage")}:</span>
                      {p.language === "both" ? t("playbooks.both") : p.language.toUpperCase()}
                    </span>
                    {p.requiresBrandSeed ? (
                      <span
                        className="flex items-center gap-1.5 font-medium text-med-ink"
                        title={lri(t("playbooks.brandSeedHint"))}
                      >
                        <IconLock className="size-3.5 shrink-0" />
                        {t("playbooks.requiresBrandSeed")}
                      </span>
                    ) : null}
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="text-meta text-ink-3">
                      {p.updatedBy ?? t("playbooks.updatedBySystem")} ·{" "}
                      <DateText>{fmtDate(p.updatedAt, locale)}</DateText>
                    </span>
                    {/* Retiring, not deleting: the row and its ninety days
                        stay. Posts the state it wants rather than "flip
                        this", so a double press is idempotent. */}
                    <ActionButton
                      action={setPlaybookActiveAction}
                      fields={{ playbookId: p.id, isActive: p.isActive ? "0" : "1" }}
                      locale={locale}
                      back={view}
                      label={p.isActive ? t("playbooks.retire") : t("playbooks.restore")}
                      variant={p.isActive ? "default" : "primary"}
                      title={lri(t("playbooks.retireHint"))}
                    />
                    <ActionLink href={href({ act: "edit", id: p.id })}>
                      {t("common.edit")}
                    </ActionLink>
                  </span>
                </div>
              </CardBody>
            </Card>
          );
        })}
      </div>

      <Note tone="warn">{t("playbooks.brandSeedHint")}</Note>
      <Note tone="neutral">{t("playbooks.outcomesHint")}</Note>
    </div>
  );
}
