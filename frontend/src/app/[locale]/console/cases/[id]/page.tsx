import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT, type Locale } from "@/i18n";
import {
  currentPrincipal,
  getCase,
  listCases,
  listPlaybooks,
  listTenants,
} from "@/lib/data";
import type { Principal } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { fmtDate, fmtDateTime, fmtNum, fmtPct, relative } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  DataRow,
  DateText,
  Hash,
  Identifier,
  MilestoneTag,
  Note,
  Num,
  SeverityBanner,
  SeverityChip,
  StateChip,
  TableWrap,
  TD,
  TenantMark,
  TH,
} from "@/components/ui/primitives";
import { Tabs } from "@/components/chrome/interactive";
import {
  AgentPanel,
  EvidencePanel,
  HistoryPanel,
  ScorePanel,
} from "@/components/domain/evidence";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  CommentPanel,
  DraftTakedownPanel,
  RejectProposalPanel,
  RaiseEscalationPanel,
  EscalateTakedownPanel,
  FalsePositivePanel,
  ModifyDraftPanel,
  RejectDraftPanel,
  SeverityPanel,
  StatePanel,
} from "@/components/domain/actions";
import type { ProviderPlaybook } from "@/lib/types";
import {
  approveTakedownAction,
  assignCaseAction,
  confirmRemediationAction,
  requestApprovalAction,
  submitTakedownAction,
} from "@/lib/caseActions";
import type { Case } from "@/lib/types";

/* No `generateStaticParams`: nothing on this route is prerendered. The ids
   are per-tenant data behind an authenticated endpoint, so there is no
   build-time answer to "which ones?" — and guessing one would bake a client
   into the build. Cache Components rejects an empty list outright, which is
   the same conclusion stated by the framework. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function CaseDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string; id: string }>;
  /* `?act=` names the open action panel; `?error=&m=&mAr=` carries a refusal
     back from the action that produced it. Both are URL state rather than
     client state, which is what makes a half-finished decision linkable,
     reload-proof and workable with scripting off. */
  searchParams: Promise<{
    act?: string;
    /* Which row an open panel or a refusal belongs to, where a screen has
       several of one kind of thing on it — several agent runs, say. Scoped
       the same way the tenant admin screen scopes its row panels. */
    id?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale, id } = await params;
  if (!isLocale(locale)) notFound();
  const kase = await getCase(id);
  if (!kase) notFound();

  const t = makeT(locale);
  const query = await searchParams;
  /* Needed for two different things: `user.id`, so "assign to me" has
     somebody to assign to, and `capabilities`, so a control this role cannot
     use is disabled with its missing capability named rather than silently
     absent. Neither decides anything — the endpoints re-check (FR-RBAC-02). */
  const me = await currentPrincipal();
  const tenant = (await listTenants()).find((x) => x.id === kase.tenantId)!;

  /* Where every action on this screen returns to. Built from the path
     parameter rather than read back off the request, because this is the
     exact prefix the actions check a submitted `return` against. */
  const back = `/${locale}/console/cases/${encodeURIComponent(id)}`;
  const panel = query.act ?? "";
  const openId = query.id ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));

  /* `?id=` names one agent run, and the run it names is on the agents tab.
     Every panel on this screen renders above the tab strip, so the panel
     itself is visible whichever tab is open — but the proposal the note is
     about would not be, and a panel asking what was wrong with an output
     you cannot see is a panel you cannot answer. The tab strip holds its
     own state, so the server seeds the initial value; nothing else needs
     this, which is why no other panel sets `?id=`. */
  const agentRun = openId ? kase.agentRuns.find((run) => run.id === openId) : undefined;
  const reviewing = panel === "proposal" ? agentRun : undefined;
  const initialTab = agentRun ? "agents" : undefined;

  /* Only for the drafting panel. It is a platform-wide configuration read,
     and every other view of this screen has no use for it. */
  const playbooks: ProviderPlaybook[] = panel === "draft" ? await listPlaybooks() : [];

  /* Panels are rendered here, on the server, and handed to the client tab
     strip as nodes. Every panel therefore ships in the static HTML, so
     switching tabs during the demo is instant and needs no request. */
  const panels = [
    {
      id: "overview",
      label: t("caseDetail.overview"),
      content: (
        <Overview
          kase={kase}
          t={t}
          locale={locale}
          me={me}
          back={back}
          panel={panel}
          error={error}
        />
      ),
    },
    {
      id: "evidence",
      label: t("caseDetail.evidence"),
      count: kase.evidence.length,
      content: <EvidencePanel kase={kase} t={t} locale={locale} />,
    },
    {
      id: "scoring",
      label: t("caseDetail.scoring"),
      count: kase.factors.length,
      content: <ScorePanel kase={kase} t={t} locale={locale} />,
    },
    {
      id: "agents",
      label: t("caseDetail.agents"),
      count: kase.agentRuns.length || undefined,
      content: (
        <AgentPanel
          kase={kase}
          t={t}
          locale={locale}
          capabilities={me.capabilities}
          back={back}
        />
      ),
    },
    ...(kase.takedown
      ? [
          {
            id: "takedown",
            label: t("caseDetail.takedown"),
            content: (
              <TakedownPanel
                kase={kase}
                t={t}
                locale={locale}
                me={me}
                back={back}
              />
            ),
          },
        ]
      : []),
    {
      id: "history",
      label: t("caseDetail.history"),
      count: kase.events.length,
      content: <HistoryPanel kase={kase} t={t} locale={locale} />,
    },
  ];

  return (
    <div className="flex flex-col gap-5">
      {/* Breadcrumb */}
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/cases`} className="hover:text-ink hover:underline">
          {t("cases.title")}
        </Link>
        <Chevron size={11} />
        <span className="ident text-ink-2">{kase.ref}</span>
      </nav>

      {/* Case header. Identity, severity and state are the three things an
          analyst needs before anything else, so they sit above the tabs and
          stay visible regardless of which panel is open. */}
      <Card>
        <CardBody className="flex flex-col gap-4 px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
            <div className="flex min-w-0 flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <SeverityBanner severity={kase.severity} label={t(`severity.${kase.severity}`)} />
                <StateChip state={kase.state} label={t(`state.${kase.state}`)} />
                <MilestoneTag milestone={kase.milestone} />
              </div>
              <h1 className="display min-w-0 text-head leading-tight">
                <Identifier value={kase.identifier} punycode={kase.punycode} confusable={kase.confusable} />
              </h1>
              <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-body text-ink-3">
                <span>{t(`abuse.${kase.abuseType}`)}</span>
                <span aria-hidden>·</span>
                <span>{t(`hosting.${kase.hostingState}`)}</span>
                <span aria-hidden>·</span>
                <span>
                  {t("findings.source")}: {t(`findings.sources.${kase.source}`)}
                </span>
              </p>
            </div>

            <div className="flex shrink-0 flex-col items-end gap-2.5">
              <Link
                href={`/${locale}/console/admin/${tenant.id}`}
                className="flex items-center gap-2 hover:underline"
              >
                <TenantMark mark={tenant.mark} accent={tenant.accent} size="md" />
                <span className="flex flex-col items-end leading-tight">
                  <span className="text-ui font-medium text-ink">
                    {locale === "ar" ? tenant.nameAr : tenant.name}
                  </span>
                  <span className="text-meta text-ink-3">{t(`admin.${tenant.tier}`)}</span>
                </span>
              </Link>
              <div className="flex flex-wrap items-center justify-end gap-1.5">
                {kase.assignee === me.user.name ? (
                  <ActionButton
                    action={assignCaseAction}
                    fields={{ caseId: kase.id, assigneeId: "" }}
                    locale={locale}
                    back={back}
                    label={t("actions.unassign")}
                  />
                ) : (
                  <ActionButton
                    action={assignCaseAction}
                    fields={{ caseId: kase.id, assigneeId: me.user.id }}
                    locale={locale}
                    back={back}
                    label={t("cases.assignToMe")}
                    disabled={!me.capabilities.includes("case.assign")}
                    title={
                      me.capabilities.includes("case.assign")
                        ? undefined
                        : t("actions.needsCapability", { capability: "case.assign" })
                    }
                  />
                )}
                <ActionLink href={`${back}?act=state`}>{t("actions.changeState")}</ActionLink>
                <ActionLink href={`${back}?act=severity`}>
                  {t("caseDetail.overrideSeverity")}
                </ActionLink>
                {/* Where the approval workflow starts. Offered on a confirmed
                    case with no draft yet — before confirmation there is
                    nothing to assert to a provider, and after one exists the
                    takedown tab owns it. */}
                {!kase.takedown && kase.state === "confirmed" ? (
                  <ActionLink href={`${back}?act=draft`} variant="primary">
                    {t("caseDetail.draftTakedown")}
                  </ActionLink>
                ) : null}
                {me.capabilities.includes("escalation.decide") ? (
                  <ActionLink href={`${back}?act=raise`}>
                    {t("actions.raiseEscalation")}
                  </ActionLink>
                ) : null}
              </div>
            </div>
          </div>

          {/* Key facts strip.
              Each row declares what kind of value it carries. Numerics and
              identifiers get the mono/isolated treatment; prose does not —
              wrapping a person's name in <Num> renders it in monospace.
              The wrapper is inline rather than `.num` on the <dd> because an
              LTR-isolated BLOCK resolves `text-align: start` against its own
              direction, pinning the value left while its Arabic label sits
              right. */}
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t border-border pt-3.5 sm:grid-cols-4 lg:grid-cols-6">
            {(
              [
                [t("cases.detected"), fmtDate(kase.firstDetected, locale), "date"],
                [t("cases.lastSeen"), relative(kase.lastSeen, t), "text"],
                [t("cases.detections"), fmtNum(kase.detections, locale), "num"],
                [
                  t("caseDetail.scoreTotal"),
                  `${fmtNum(kase.score, locale)} / ${fmtNum(kase.scoreMax, locale)}`,
                  "num",
                ],
                [t("cases.assignee"), kase.assignee ?? t("cases.unassigned"), "text"],
                [t("caseDetail.campaign"), kase.campaignId ?? t("common.none"), "ident"],
              ] as const
            ).map(([label, value, kind]) => (
              <div key={label} className="flex min-w-0 flex-col gap-0.5">
                <dt className="label">{label}</dt>
                <dd className="min-w-0 truncate text-ui text-ink">
                  {kind === "num" ? (
                    <Num>{value}</Num>
                  ) : kind === "date" ? (
                    <DateText>{value}</DateText>
                  ) : kind === "ident" ? (
                    <span className="ident">{value}</span>
                  ) : (
                    value
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </CardBody>
      </Card>

      {/* The open action panel, directly beneath the controls that open it.
          One place rather than one per button, so a refusal always lands in
          the same spot whichever control produced it. */}
      {panel === "state" ? (
        <StatePanel
          kase={kase}
          capabilities={me.capabilities}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "severity" ? (
        <SeverityPanel
          kase={kase}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "fp" ? (
        <FalsePositivePanel
          kase={kase}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "draft" ? (
        <DraftTakedownPanel
          kase={kase}
          playbooks={playbooks}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "raise" ? (
        <RaiseEscalationPanel
          kase={kase}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "reject" && kase.takedown ? (
        <RejectDraftPanel
          takedown={kase.takedown}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "modify" && kase.takedown ? (
        <ModifyDraftPanel
          takedown={kase.takedown}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {panel === "escalate" && kase.takedown ? (
        <EscalateTakedownPanel
          takedown={kase.takedown}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {/* The only panel here opened from a row rather than from a single
          control, because a case can carry several agent runs. `?id=` names
          which one; a stale id draws nothing rather than guessing. */}
      {reviewing ? (
        <RejectProposalPanel
          run={reviewing}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}

      {/* A refusal from an action that has no panel of its own — approve,
          submit, assign, accept a proposal — would otherwise have nowhere
          to be read. */}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {/* Four-eyes notice: shown wherever an approval is pending and the
          signed-in user is not eligible to grant it. */}
      {kase.state === "pending_approval" && kase.takedown ? (
        <ApprovalBar kase={kase} t={t} locale={locale} back={back} />
      ) : null}

      <Tabs panels={panels} initial={initialTab} />
    </div>
  );
}

/** The approval decision. The drafting analyst cannot approve their own
 *  draft (FR-RBAC-01); when that is the case the button is disabled and the
 *  reason is stated in words rather than merely hidden. */
function ApprovalBar({
  kase,
  t,
  locale,
  back,
}: {
  kase: Case;
  t: ReturnType<typeof makeT>;
  locale: Locale;
  back: string;
}) {
  const td = kase.takedown!;

  /* The server computed this for the signed-in principal: role, plus the
     four-eyes rule where the tenant requires it (FR-RBAC-01). Re-deriving
     it here from a name comparison would be a second implementation of the
     rule, and the one on screen would be the one that could be wrong. It is
     for rendering only — approval is re-checked on the call. */
  const isOwnDraft = !td.canApprove;

  return (
    <Card className="border-accent-border bg-accent-subtle/45">
      <CardBody className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-3.5">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="label">{t("review.groups.approvals")}</p>
          <p className="text-ui text-ink">
            {t("caseDetail.provider")}: <span className="font-medium">{td.provider}</span>
            <span className="mx-1.5 text-ink-3" aria-hidden>
              ·
            </span>
            <span className="ident text-body text-ink-2">{td.playbook}</span>
          </p>
          <p className="text-body text-ink-3">
            {t("caseDetail.actor")}: {td.draftedBy} · {fmtDateTime(td.draftedAt, locale)}
          </p>
        </div>

        <div className="flex shrink-0 flex-col items-end gap-1.5">
          <div className="flex gap-1.5">
            {/* Disabled on your own draft, and refused by the service as well
                — which is the one that counts (AC-M3-03). */}
            <ActionButton
              action={approveTakedownAction}
              fields={{ takedownId: td.id }}
              locale={locale}
              back={back}
              label={t("review.approve")}
              variant="primary"
              disabled={isOwnDraft}
              title={isOwnDraft ? t("review.cannotApproveOwn") : undefined}
            />
            <ActionLink href={`${back}?act=modify`}>{t("review.modify")}</ActionLink>
            <ActionLink href={`${back}?act=reject`} variant="danger">
              {t("review.reject")}
            </ActionLink>
          </div>
          {isOwnDraft ? (
            <p className="text-meta font-medium text-crit-ink">{t("review.cannotApproveOwn")}</p>
          ) : (
            <p className="text-meta text-ink-3">{t("review.groups.approvalsHint")}</p>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

/** Case states in which "the content is gone" is a claim somebody could
 *  honestly make. The endpoint itself only checks the capability, so this is
 *  about not inviting a confirmation before anything has been asked of a
 *  provider. */
const CONFIRMABLE: ReadonlySet<Case["state"]> = new Set([
  "submitted",
  "under_review",
  "resolved_removed",
]);

async function Overview({
  kase,
  t,
  locale,
  me,
  back,
  panel,
  error,
}: {
  kase: Case;
  t: ReturnType<typeof makeT>;
  locale: Locale;
  me: Principal;
  back: string;
  panel: string;
  error?: string;
}) {
  /* Resolved together: a case can carry several infrastructure links, and
     fetching them one after another would make this panel the slowest part
     of the page. */
  const related = (
    await Promise.all(
      (kase.relatedCaseIds ?? []).map(async (r) => ({
        link: r,
        kase: await getCase(r.id),
      })),
    )
  ).filter((r) => r.kase);

  const siblings = kase.campaignId
    ? (await listCases({ campaignId: kase.campaignId, limit: 100 })).filter(
        (c) => c.id !== kase.id,
      )
    : [];

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,340px)]">
      <div className="flex flex-col gap-5">
        <Card>
          <CardHead title={t("caseDetail.summary")} dense />
          <CardBody className="px-5 py-1">
            <dl className="flex flex-col">
              <DataRow label={t("caseDetail.finalUrl")} mono>
                {/* Never a live link to the abusive host. */}
                {kase.whois.finalUrl}
              </DataRow>
              <DataRow label={t("caseDetail.registrar")}>{kase.whois.registrar}</DataRow>
              <DataRow label={t("caseDetail.registrant")}>
                {kase.whois.registrant ?? (
                  <span className="text-ink-3">{t("caseDetail.withheld")}</span>
                )}
              </DataRow>
              <DataRow label={t("caseDetail.registered")}>
                {fmtDate(kase.whois.registeredAt, locale)}
              </DataRow>
              <DataRow label={t("caseDetail.ipAddress")} mono>{kase.whois.ip}</DataRow>
              <DataRow label={t("caseDetail.asn")}>{kase.whois.asn}</DataRow>
              <DataRow label={t("caseDetail.country")}>{kase.whois.country}</DataRow>
              <DataRow label={t("caseDetail.nameservers")} mono>
                {kase.whois.nameservers.length ? (
                  <span className="flex flex-col gap-0.5">
                    {kase.whois.nameservers.map((ns) => (
                      <span key={ns}>{ns}</span>
                    ))}
                  </span>
                ) : (
                  "—"
                )}
              </DataRow>
              <DataRow label={t("caseDetail.mxPresent")}>
                <span className="flex flex-wrap items-center gap-2">
                  <span className={kase.whois.mx ? "font-medium text-high-ink" : ""}>
                    {kase.whois.mx ? t("common.yes") : t("common.no")}
                  </span>
                  {kase.whois.mx ? (
                    <span className="text-meta text-ink-3">{t("caseDetail.mxHint")}</span>
                  ) : null}
                </span>
              </DataRow>
              {kase.whois.certIssuer ? (
                <>
                  <DataRow label={t("caseDetail.certIssuer")}>{kase.whois.certIssuer}</DataRow>
                  <DataRow label={t("caseDetail.certSeen")}>
                    {fmtDateTime(kase.whois.certFirstSeen!, locale)}
                  </DataRow>
                </>
              ) : null}
            </dl>
          </CardBody>
        </Card>

        {kase.whois.redirectChain.length ? (
          <Card>
            <CardHead title={t("caseDetail.redirectChain")} dense />
            <CardBody className="px-5 py-4">
              <ol className="flex flex-col gap-1.5" dir="ltr">
                {kase.whois.redirectChain.map((url, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span className="num mt-px shrink-0 text-meta text-ink-3">{i + 1}</span>
                    <span className="ident min-w-0 text-body text-ink-2">{url}</span>
                  </li>
                ))}
              </ol>
            </CardBody>
          </Card>
        ) : null}

        {/* Rendered whether or not there are comments: a case with none is
            exactly the case that needs the composer. */}
        <Card>
          <CardHead title={t("caseDetail.comments")} dense />
          <CardBody className="flex flex-col gap-3.5 px-5 py-4">
            {kase.comments.map((c) => (
              <div key={c.id} className="flex flex-col gap-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-body font-medium text-ink">{c.author}</span>
                  <span className="text-meta text-ink-3">{t(`roles.${c.role}`)}</span>
                  <span
                    className={cn(
                      "rounded-xs border px-1 py-px text-micro font-bold uppercase tracking-wider",
                      c.visibility === "client_visible"
                        ? "border-accent-border bg-accent-subtle text-accent-text"
                        : "border-border bg-sunken text-ink-3",
                    )}
                  >
                    {c.visibility === "client_visible"
                      ? t("caseDetail.clientVisible")
                      : t("caseDetail.internalNote")}
                  </span>
                  <span className="date ms-auto text-meta text-ink-3">
                    {fmtDateTime(c.at, locale)}
                  </span>
                </div>
                <p className="border-s-2 border-s-border ps-3 text-ui leading-relaxed text-ink-2">
                  {locale === "ar" ? c.bodyAr : c.body}
                </p>
              </div>
            ))}

            <div
              className={
                kase.comments.length ? "border-t border-border pt-3.5" : undefined
              }
            >
              <CommentPanel
                kase={kase}
                t={t}
                locale={locale}
                back={back}
                closeHref=""
                error={panel === "comment" ? error : undefined}
              />
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="flex flex-col gap-5">
        {related.length ? (
          <Card>
            <CardHead title={t("caseDetail.relatedCases")} dense />
            <CardBody className="flex flex-col gap-3 px-4 py-4">
              {related.map(({ link, kase: rc }) => (
                <Link
                  key={link.id}
                  href={`/${locale}/console/cases/${link.id}`}
                  className="group flex flex-col gap-1.5 rounded-sm border border-border bg-sunken px-3 py-2.5 hover:border-border-strong"
                >
                  <span className="flex items-center justify-between gap-2">
                    <SeverityChip severity={rc!.severity} label={t(`severity.${rc!.severity}`)} size="sm" />
                    <span className="num text-meta text-ink-3">
                      {fmtPct(link.confidence, locale)}
                    </span>
                  </span>
                  <span className="ident text-body font-medium text-ink group-hover:underline">
                    {rc!.identifier}
                  </span>
                  <span className="text-meta leading-snug text-ink-3">
                    <span className="label">{t("caseDetail.sharedAttribute")}</span>{" "}
                    {locale === "ar" ? link.attributeAr : link.attribute}
                  </span>
                </Link>
              ))}
            </CardBody>
          </Card>
        ) : null}

        {siblings.length ? (
          <Card>
            <CardHead
              title={t("caseDetail.campaign")}
              caption={kase.campaignId}
              dense
            />
            <CardBody pad={false} className="px-2 py-2">
              <TableWrap>
                <thead>
                  <tr>
                    <TH>{t("cases.identifier")}</TH>
                    <TH width="88px">{t("state.label")}</TH>
                  </tr>
                </thead>
                <tbody>
                  {siblings.map((s) => (
                    <tr key={s.id}>
                      <TD>
                        <Link
                          href={`/${locale}/console/cases/${s.id}`}
                          className="ident text-body text-ink hover:underline"
                        >
                          {s.identifier}
                        </Link>
                      </TD>
                      <TD>
                        <StateChip state={s.state} label={t(`state.${s.state}`)} />
                      </TD>
                    </tr>
                  ))}
                </tbody>
              </TableWrap>
            </CardBody>
          </Card>
        ) : null}

        {kase.remediationConfirmedBy ? (
          <Card className="border-ok/30 bg-ok-subtle/40">
            <CardBody className="px-4 py-3.5">
              <p className="label">{t("portal.confirmed")}</p>
              <p className="mt-1 text-ui text-ink">{kase.remediationConfirmedBy}</p>
              <p className="mt-0.5 text-meta text-ink-3">
                <DateText>{fmtDateTime(kase.remediationConfirmedAt!, locale)}</DateText>
              </p>
            </CardBody>
          </Card>
        ) : CONFIRMABLE.has(kase.state) &&
          me.capabilities.includes("remediation.confirm") ? (
          <Card>
            <CardBody className="flex flex-col items-start gap-2.5 px-4 py-3.5">
              <p className="label">{t("portal.confirmed")}</p>
              {/* Resolution is set from observed state, never from the
                  provider saying so — which is what this records. */}
              <Note tone="warn">{t("takedowns.reVerifyNote")}</Note>
              <ActionButton
                action={confirmRemediationAction}
                fields={{ caseId: kase.id }}
                locale={locale}
                back={back}
                label={t("actions.confirmRemoval")}
                variant="primary"
              />
            </CardBody>
          </Card>
        ) : null}
      </div>
    </div>
  );
}

/** Takedown states in which a provider has been asked and has not answered,
 *  so escalating is the next move rather than a premature one. */
const ESCALATABLE: ReadonlySet<NonNullable<Case["takedown"]>["state"]> = new Set([
  "submitted",
  "acknowledged",
  "under_review",
  "no_response",
]);

function TakedownPanel({
  kase,
  t,
  locale,
  me,
  back,
}: {
  kase: Case;
  t: ReturnType<typeof makeT>;
  locale: Locale;
  me: Principal;
  back: string;
}) {
  const td = kase.takedown!;
  const canSubmit = me.capabilities.includes("takedown.submit");
  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,320px)]">
      <Card>
        <CardHead
          title={locale === "ar" ? td.subjectAr : td.subject}
          caption={`${t("caseDetail.provider")}: ${td.provider}`}
          dense
        />
        <CardBody className="flex flex-col gap-4 px-5 py-4">
          <Note tone="accent">{t("caseDetail.redacted")}</Note>
          {/* Provider-appropriate prose, not a bulk template (FR-TKD-05). */}
          <div className="whitespace-pre-wrap rounded-sm border border-border bg-sunken p-4 text-ui leading-relaxed text-ink-2">
            {locale === "ar" ? td.bodyAr : td.body}
          </div>
          {td.manifest.length ? (
            <div>
              <p className="label mb-2">{t("caseDetail.evidenceManifest")}</p>
              <ul className="flex flex-col gap-1.5">
                {td.manifest.map((m) => (
                  <li
                    key={m.evidenceId}
                    className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-border py-1.5 last:border-0"
                  >
                    <span className="text-body text-ink">
                      {locale === "ar" ? m.labelAr : m.label}
                    </span>
                    <Hash sha={m.sha256} verified />
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <div className="flex flex-col gap-5">
        <Card>
          <CardHead title={t("caseDetail.takedown")} dense />
          <CardBody className="px-4 py-1">
            <dl className="flex flex-col">
              <DataRow label={t("state.label")}>
                <span className="font-medium">{t(`state.${stateForTakedown(td.state)}`)}</span>
              </DataRow>
              <DataRow label={t("caseDetail.playbook")} mono>{td.playbook}</DataRow>
              <DataRow label={t("caseDetail.channel")}>
                {td.channel === "email"
                  ? "Email (abuse address)"
                  : td.channel === "api"
                    ? "Provider API"
                    : "Web form — manual lodgement"}
              </DataRow>
              <DataRow label={t("caseDetail.actor")}>{td.draftedBy}</DataRow>
              {td.approvedBy ? (
                <DataRow label={t("review.approve")}>{td.approvedBy}</DataRow>
              ) : null}
              {td.submittedAt ? (
                <DataRow label={t("takedowns.submitted")}>
                  {fmtDateTime(td.submittedAt, locale)}
                </DataRow>
              ) : null}
              <DataRow label={t("takedowns.escalateAfter")}>
                <Num>{fmtNum(td.escalateAfterDays, locale)}</Num>{" "}
                {t("takedowns.daysOpen")}
              </DataRow>
              <DataRow label={t("takedowns.sandbox")}>
                {td.sandbox ? t("common.yes") : t("common.no")}
              </DataRow>
            </dl>
          </CardBody>
        </Card>

        {/* What this draft is waiting for, as the one control that moves it.
            Only ever one stage is offered: a draft that has not been sent for
            approval cannot be submitted, and the state machine refuses it
            regardless of what the screen drew. */}
        <Card>
          <CardHead title={t("actions.panelTitle")} dense />
          <CardBody className="flex flex-wrap items-center gap-1.5 px-4 py-3.5">
            {td.state === "drafted" ? (
              <ActionButton
                action={requestApprovalAction}
                fields={{ takedownId: td.id }}
                locale={locale}
                back={back}
                label={t("actions.requestApproval")}
                variant="primary"
              />
            ) : null}

            {td.state === "approved" ? (
              <ActionButton
                action={submitTakedownAction}
                fields={{ takedownId: td.id }}
                locale={locale}
                back={back}
                label={t("review.submitDraft")}
                variant="primary"
                disabled={!canSubmit}
                title={
                  canSubmit
                    ? t("actions.submitHint")
                    : t("actions.needsCapability", { capability: "takedown.submit" })
                }
              />
            ) : null}

            {ESCALATABLE.has(td.state) ? (
              <ActionLink href={`${back}?act=escalate`}>{t("takedowns.escalate")}</ActionLink>
            ) : null}

            {/* Editable right up to approval, and again once a provider has
                turned it down — that rejection is the point at which the
                wording or the playbook needs changing. */}
            {td.state === "drafted" ||
            td.state === "pending_approval" ||
            td.state === "rejected" ? (
              <ActionLink href={`${back}?act=modify`}>{t("actions.modifyDraft")}</ActionLink>
            ) : null}
          </CardBody>
        </Card>

        <Note tone="warn">{t("takedowns.reVerifyNote")}</Note>
      </div>
    </div>
  );
}

/** Takedown states and case states overlap but are not identical; map the
 *  takedown's own state onto a case-state label for display. */
function stateForTakedown(s: NonNullable<Case["takedown"]>["state"]): Case["state"] {
  switch (s) {
    case "drafted":
      return "takedown_drafted";
    case "pending_approval":
      return "pending_approval";
    case "approved":
    case "submitted":
      return "submitted";
    case "acknowledged":
    case "under_review":
      return "under_review";
    case "removed":
      return "resolved_removed";
    case "rejected":
      return "resolved_rejected";
    default:
      return "submitted";
  }
}
