import type { Locale, T } from "@/i18n";
import type { Case, EvidenceObject } from "@/lib/types";
import { fmtBytes, fmtDateTime, fmtNum, fmtPct, fsi, lri } from "@/lib/format";
import { evidenceImageHref } from "@/lib/data";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DataRow,
  DateText,
  Hash,
  Meter,
  Note,
  Num,
  TableWrap,
  TD,
  TH,
} from "@/components/ui/primitives";
import { Disclosure } from "@/components/chrome/interactive";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  acceptProposalAction,
  runInvestigationAction,
  runTriageAction,
} from "@/lib/agentActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Evidence presentation.
 *
 * Two rules govern every component in this file:
 *
 *  1. Captured content is INERT. Markup is escaped text inside a <pre>; it
 *     is never injected as HTML, never put in a live iframe, and never
 *     given a clickable link to the abusive host (FR-CAP-06). A demo that
 *     got this wrong would be teaching the client the wrong habit.
 *  2. Every object shows its hash and verification state, because the
 *     evidence is only worth as much as its provenance (FR-CAP-03).
 * ───────────────────────────────────────────────────────────────────────── */

/** A drawn stand-in for a captured screenshot, used when there is no real one.
 *
 *  Deliberately a diagram, not a fake screenshot: it shows the *shape* of
 *  what was captured (brand bar, two credential fields, a submit button)
 *  and is visibly a schematic, so nobody in the room mistakes it for a real
 *  captured page or for a real institution's site.
 *
 *  This used to be what every case showed, including on the client's own case
 *  page in the portal — where it was their primary visual proof. It is now the
 *  fallback: `CapturedScreenshot` below renders the stored PNG when the case
 *  has one, and falls back here when the capture was mock-generated, failed,
 *  or has been tiered to offsite storage. Each of those says which it is,
 *  because "we drew this" and "the capture failed" are different facts. */
export function CapturedPageMock({
  kind = "login",
  label,
  caption,
}: {
  kind?: "login" | "social" | "careers" | "parked";
  label: string;
  /** Why a schematic is being shown. Omitted, the figure carries no caption —
   *  a diagram with no explanation is the thing this component used to be.
   *  Passed in already translated, which is why this component no longer
   *  takes a locale: the sentence depends on *which* of four states produced
   *  the schematic, and only the caller knows that. */
  caption?: string;
}) {
  return (
    <figure className="flex flex-col gap-2">
      <div className="relative overflow-hidden rounded-sm border border-border-strong bg-sunken">
        {/* Browser chrome strip — establishes that this is a page capture. */}
        <div className="flex items-center gap-1.5 border-b border-border bg-inset px-2.5 py-1.5" dir="ltr">
          <span className="flex gap-1" aria-hidden>
            <span className="inline-block size-1.5 rounded-full bg-border-strong" />
            <span className="inline-block size-1.5 rounded-full bg-border-strong" />
            <span className="inline-block size-1.5 rounded-full bg-border-strong" />
          </span>
          <span className="ident ms-1 truncate rounded-xs bg-surface px-1.5 py-px text-micro text-ink-3">
            {label}
          </span>
        </div>

        <svg viewBox="0 0 320 200" className="block h-auto w-full" role="img" aria-label={label}>
          <rect width="320" height="200" fill="#ffffff" />

          {kind === "login" ? (
            <>
              {/* Brand bar + copied logo block */}
              <rect x="0" y="0" width="320" height="26" fill="#f1f3f7" />
              <rect x="12" y="8" width="11" height="11" rx="2" fill="#1c5fa8" />
              <rect x="28" y="10" width="46" height="7" rx="2" fill="#cfd5e0" />
              {/* Form card */}
              <rect x="86" y="46" width="148" height="128" rx="4" fill="#ffffff" stroke="#e2e6ed" />
              <rect x="100" y="60" width="54" height="6" rx="2" fill="#5f6a7d" />
              {/* Two credential fields — the mandatory score factor */}
              <rect x="100" y="76" width="120" height="17" rx="2" fill="#ffffff" stroke="#cfd5e0" />
              <rect x="106" y="82" width="34" height="5" rx="2" fill="#e2e6ed" />
              <rect x="100" y="102" width="120" height="17" rx="2" fill="#ffffff" stroke="#cfd5e0" />
              <rect x="106" y="108" width="52" height="5" rx="2" fill="#e2e6ed" />
              {/* Submit */}
              <rect x="100" y="130" width="120" height="18" rx="3" fill="#1c5fa8" />
              <rect x="138" y="136" width="44" height="6" rx="2" fill="#ffffff" opacity="0.85" />
              <rect x="100" y="158" width="72" height="5" rx="2" fill="#e7eaf0" />
            </>
          ) : kind === "social" ? (
            <>
              <circle cx="52" cy="52" r="24" fill="#eff4ff" stroke="#cfd5e0" />
              <rect x="40" y="42" width="24" height="20" rx="3" fill="#1c5fa8" />
              <rect x="88" y="38" width="112" height="9" rx="2" fill="#475569" />
              <rect x="88" y="54" width="74" height="7" rx="2" fill="#5f6a7d" />
              <rect x="88" y="68" width="92" height="6" rx="2" fill="#eab106" />
              <rect x="24" y="94" width="272" height="1" fill="#e2e6ed" />
              <rect x="24" y="106" width="128" height="6" rx="2" fill="#cfd5e0" />
              <rect x="24" y="120" width="200" height="6" rx="2" fill="#e2e6ed" />
              <rect x="24" y="134" width="172" height="6" rx="2" fill="#e2e6ed" />
              <rect x="24" y="154" width="86" height="18" rx="3" fill="#fdf6e0" stroke="#eab106" />
              <rect x="32" y="161" width="58" height="5" rx="2" fill="#7a5c04" />
            </>
          ) : kind === "careers" ? (
            <>
              <rect x="0" y="0" width="320" height="26" fill="#f1f3f7" />
              <rect x="12" y="8" width="11" height="11" rx="2" fill="#1c5fa8" />
              <rect x="28" y="10" width="54" height="7" rx="2" fill="#cfd5e0" />
              <rect x="24" y="44" width="150" height="10" rx="2" fill="#475569" />
              <rect x="24" y="62" width="220" height="6" rx="2" fill="#e2e6ed" />
              {[0, 1, 2].map((i) => (
                <g key={i}>
                  <rect x="24" y={86 + i * 34} width="272" height="26" rx="3" fill="#ffffff" stroke="#e2e6ed" />
                  <rect x="34" y={94 + i * 34} width="92" height="6" rx="2" fill="#475569" />
                  <rect x="34" y={104 + i * 34} width="62" height="5" rx="2" fill="#5f6a7d" />
                  <rect x="246" y={93 + i * 34} width="42" height="14" rx="3" fill="#eff4ff" />
                </g>
              ))}
            </>
          ) : (
            <>
              <rect x="80" y="76" width="160" height="10" rx="2" fill="#cfd5e0" />
              <rect x="104" y="96" width="112" height="7" rx="2" fill="#e2e6ed" />
              <rect x="120" y="118" width="80" height="16" rx="3" fill="#f1f3f7" stroke="#e2e6ed" />
            </>
          )}
        </svg>
      </div>
      {caption ? (
        <figcaption className="text-meta leading-snug text-ink-3">{caption}</figcaption>
      ) : null}
    </figure>
  );
}

/** The captured screenshot, or an honest account of why there is not one.
 *
 *  Four states, and they are four different facts rather than one absence:
 *
 *  - a real capture, shown as the stored PNG through the evidence proxy;
 *  - a mock-generated capture, shown as the schematic and labelled as one;
 *  - a capture that failed, where the pipeline recorded the failure as its own
 *    evidence kind and the reason is worth reading;
 *  - a capture tiered to offsite storage under the retention policy, which is
 *    not missing — it is somewhere else, and says so.
 *
 *  A plain `img` rather than `next/image`: the bytes sit behind a session, the
 *  endpoint verifies the hash before serving them, and an optimiser in front of
 *  that would either drop the cookie or cache one tenant's evidence in a layer
 *  shared with every other. */
export function CapturedScreenshot({
  kase,
  t,
  locale,
}: {
  kase: Case;
  t: T;
  locale: Locale;
}) {
  /* Viewport before full-page: it is the framing a reviewer recognises, and a
     full-page capture of a long phishing site is mostly footer. */
  const shot =
    kase.evidence.find(
      (e) => e.kind === "screenshot_viewport" && !e.synthetic && !e.tiered,
    ) ??
    kase.evidence.find((e) => e.kind === "screenshot_full" && !e.synthetic && !e.tiered);

  if (shot) {
    return (
      <figure className="flex flex-col gap-2">
        <div className="overflow-hidden rounded-sm border border-border-strong bg-sunken">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={evidenceImageHref(shot.id)}
            alt={t("caseDetail.screenshotAlt")}
            className="block h-auto w-full"
            /* Both meaningless here and both worth refusing: the host in the
               picture is hostile, and nothing about it should learn that we
               looked. */
            referrerPolicy="no-referrer"
            loading="lazy"
          />
        </div>
        <figcaption className="flex flex-wrap items-center gap-x-2 gap-y-1 text-meta leading-snug text-ink-3">
          <span>
            {t("caseDetail.capturedAt")}{" "}
            <DateText>{fmtDateTime(shot.capturedAt, locale)}</DateText>
          </span>
          <span aria-hidden>·</span>
          <Hash sha={shot.sha256} verified={shot.verified} />
        </figcaption>
      </figure>
    );
  }

  const isShot = (e: EvidenceObject) =>
    e.kind === "screenshot_viewport" || e.kind === "screenshot_full";

  const failure = kase.evidence.find((e) => e.kind === "capture_failure");
  const tiered = kase.evidence.find((e) => isShot(e) && e.tiered);
  const mocked = kase.evidence.find((e) => isShot(e) && e.synthetic);

  const kind =
    kase.abuseType === "social_impersonation" ||
    kase.abuseType === "executive_impersonation"
      ? "social"
      : kase.abuseType === "job_fraud"
        ? "careers"
        : kase.hostingState === "parked" || kase.hostingState === "unregistered"
          ? "parked"
          : "login";

  const caption = failure
    ? t("caseDetail.captureFailed")
    : tiered
      ? t("caseDetail.captureTiered")
      : mocked
        ? t("caseDetail.captureSynthetic")
        : t("caseDetail.captureNone");

  return (
    <div className="flex flex-col gap-3">
      <CapturedPageMock kind={kind} label={kase.whois.finalUrl} caption={caption} />
      {failure?.note ? (
        <Note tone="warn">{(locale === "ar" && failure.noteAr) || failure.note}</Note>
      ) : null}
    </div>
  );
}

/** Dictionary key per evidence kind.
 *
 *  Exported because the portal's case screen renders the same list and had an
 *  inline copy of this object — which TypeScript only caught as drift when two
 *  kinds were added and one copy was updated. One map, one place to add a kind.
 *  `Record<EvidenceObject["kind"], string>` is what makes a missing kind a
 *  compile error rather than a blank cell. */
export const KIND_LABEL: Record<EvidenceObject["kind"], string> = {
  screenshot_full: "caseDetail.fullPage",
  screenshot_viewport: "caseDetail.viewport",
  dom: "caseDetail.dom",
  headers: "caseDetail.headers",
  rdap: "caseDetail.rdap",
  dns: "caseDetail.dns",
  har: "caseDetail.har",
  tls: "caseDetail.tls",
  capture_failure: "health.failed",
  profile_screenshot: "caseDetail.profileScreenshot",
  profile_metadata: "caseDetail.profileMetadata",
};

export function EvidencePanel({
  kase,
  t,
  locale,
}: {
  kase: Case;
  t: T;
  locale: Locale;
}) {
  const withPayload = kase.evidence.filter((e) => e.payload);

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,420px)_1fr]">
        <Card>
          <CardHead title={t("caseDetail.evidence")} caption={t("caseDetail.screenshotNotice")} dense />
          <CardBody className="px-4 py-4">
            <CapturedScreenshot kase={kase} t={t} locale={locale} />
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("caseDetail.evidenceManifest")} dense />
          <CardBody pad={false} className="px-2 py-2">
            <TableWrap>
              <thead>
                <tr>
                  <TH>{t("caseDetail.evidence")}</TH>
                  <TH width="78px" align="end">
                    {t("common.total")}
                  </TH>
                  <TH width="190px">{t("caseDetail.contentHash")}</TH>
                  <TH width="58px" align="end">
                    #
                  </TH>
                </tr>
              </thead>
              <tbody>
                {kase.evidence.map((e) => (
                  <tr key={e.id}>
                    <TD>
                      <span className="block text-body font-medium text-ink">
                        {t(KIND_LABEL[e.kind])}
                      </span>
                      <span className="ident block text-micro text-ink-3">{e.id}</span>
                    </TD>
                    <TD align="end">
                      <span className="num text-body text-ink-2">
                        {fmtBytes(e.sizeBytes, locale)}
                      </span>
                    </TD>
                    <TD>
                      <Hash sha={e.sha256} verified={e.verified} />
                    </TD>
                    <TD align="end">
                      <span className="num text-meta text-ink-3">{fmtNum(e.chainIndex, locale)}</span>
                    </TD>
                  </tr>
                ))}
              </tbody>
            </TableWrap>

            <div className="flex flex-col gap-2 px-3 pb-1 pt-3">
              <Note tone="good">{t("caseDetail.hashVerified")}</Note>
              {/* Built from parts rather than one interpolated string:
                  a datetime and a version embedded in Arabic prose are
                  reordered by the bidi algorithm unless each is its own
                  isolated run. */}
              <Note>
                {locale === "ar" ? "التقطت في" : "Captured"}{" "}
                <DateText>
                  {fmtDateTime(kase.evidence[0]?.capturedAt ?? kase.firstDetected, locale)}
                </DateText>{" "}
                {locale === "ar" ? "بواسطة" : "by"}{" "}
                <span className="ident">{kase.evidence[0]?.agentVersion ?? "—"}</span>
              </Note>
            </div>
          </CardBody>
        </Card>
      </div>

      {/* Captured payloads. Escaped text in a scroll container — never
          rendered, never executed, never linked. */}
      {withPayload.length ? (
        <Card>
          <CardHead title={t("caseDetail.dom")} caption={t("caseDetail.domWarning")} dense />
          <CardBody className="flex flex-col gap-4 px-4 py-4">
            {withPayload.map((e) => (
              <Disclosure
                key={e.id}
                defaultOpen={e.kind === "dom"}
                summary={
                  <span className="flex items-center gap-2">
                    {t(KIND_LABEL[e.kind])}
                    <span className="ident text-micro font-normal text-ink-3">{e.id}</span>
                  </span>
                }
              >
                <pre
                  dir="ltr"
                  className="max-h-[320px] overflow-auto rounded-sm border border-border bg-sunken p-3 font-mono text-meta leading-relaxed text-ink-2"
                >
                  {e.payload}
                </pre>
              </Disclosure>
            ))}
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}

/** Explainable score breakdown. The whole point is that a human can read
 *  why a severity was set, so weights are shown as both number and bar and
 *  nothing is hidden behind a tooltip. */
export function ScorePanel({ kase, t, locale }: { kase: Case; t: T; locale: Locale }) {
  const sorted = [...kase.factors].sort((a, b) => b.weight - a.weight);
  const maxWeight = Math.max(...sorted.map((f) => f.weight));

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(0,320px)]">
      <Card>
        <CardHead title={t("caseDetail.scoring")} caption={t("caseDetail.scoreExplain")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap>
            <thead>
              <tr>
                <TH>{t("caseDetail.factor")}</TH>
                <TH width="150px">{t("caseDetail.weight")}</TH>
              </tr>
            </thead>
            <tbody>
              {sorted.map((f) => (
                <tr key={f.id}>
                  <TD>
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="text-body font-medium text-ink">
                        {locale === "ar" ? f.labelAr : f.label}
                      </span>
                      {f.mandatory ? (
                        <span className="rounded-xs border border-crit/35 bg-crit-subtle px-1 py-px text-micro font-bold uppercase tracking-wider text-crit-ink">
                          {t("scoring.mandatory")}
                        </span>
                      ) : null}
                    </span>
                    {(locale === "ar" ? f.detailAr : f.detail) ? (
                      <span className="mt-0.5 block text-meta leading-snug text-ink-3">
                        {locale === "ar" ? f.detailAr : f.detail}
                      </span>
                    ) : null}
                  </TD>
                  <TD>
                    <span className="flex items-center gap-2">
                      <span className="num w-6 shrink-0 text-end text-body font-medium text-ink">
                        {f.weight}
                      </span>
                      <Meter
                        value={f.weight}
                        max={maxWeight}
                        tone={f.mandatory ? "crit" : "ink"}
                        className="min-w-0 grow"
                      />
                    </span>
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      <div className="flex flex-col gap-5">
        <Card>
          <CardHead title={t("caseDetail.scoreTotal")} dense />
          <CardBody className="px-4 py-4">
            <p className="flex items-baseline gap-1.5">
              <span className="num text-hero font-medium leading-none text-ink">
                {fmtNum(kase.score, locale)}
              </span>
              <span className="text-ui text-ink-3">
                {t("caseDetail.scoreOf")} {fmtNum(kase.scoreMax, locale)}
              </span>
            </p>
            <Meter value={kase.score} max={kase.scoreMax} tone="crit" className="mt-3" />
            {kase.severityOverriddenBy ? (
              <Note tone="warn">
                {t("caseDetail.overriddenBy")}: {kase.severityOverriddenBy}
              </Note>
            ) : null}
          </CardBody>
        </Card>

        {/* Three-stage visual similarity, cheapest first. Showing the stages
            explains why this is affordable at scale. */}
        <Card>
          <CardHead title={t("caseDetail.visualSimilarity")} dense />
          <CardBody className="flex flex-col gap-3 px-4 py-4">
            <dl className="flex flex-col">
              <DataRow label={t("caseDetail.stage1")}>
                {locale === "ar" ? "مسافة" : "distance"}{" "}
                <Num>{fmtNum(kase.visual.phash, locale)}</Num>
              </DataRow>
              <DataRow label={t("caseDetail.stage2")}>
                <span className="num">{kase.visual.clip.toFixed(2)}</span>
              </DataRow>
              {kase.visual.vision != null ? (
                <DataRow label={t("caseDetail.stage3")}>
                  <span className="num">{fmtPct(kase.visual.vision, locale)}</span>
                </DataRow>
              ) : null}
              <DataRow label={t("caseDetail.referenceAsset")} mono>
                {kase.visual.reference}
              </DataRow>
            </dl>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

/* Why an invocation produced nothing to review.
 *
 * Anything other than `ok` means there is no proposal on the card, and the
 * reason is the interesting part: FR-AI-09 routes invalid output to a human,
 * and FR-AI-10 requires an unreachable provider or an exhausted budget to be
 * visible as a gap rather than as an absence. So the card says which of the
 * three happened, and says in the same breath that detection and scoring
 * were unaffected — otherwise "the agent failed" reads as "the platform
 * failed". */
const OUTCOME_NOTE = {
  schema_invalid: "caseDetail.outcomeInvalid",
  unavailable: "caseDetail.outcomeUnavailable",
  budget_exceeded: "caseDetail.outcomeBudget",
} as const;

/** Agent output. Every claim is tagged observed-or-inferred and carries the
 *  evidence ids it rests on, and the whole panel is framed as a proposal.
 *
 *  The review controls live here rather than in a queue because a proposal
 *  cannot be judged without the evidence it cites, and that is on this
 *  screen. Accepting records agreement and nothing else: it does not set the
 *  severity or the abuse type. Changing either is `overrideSeverityAction`,
 *  with its own mandatory reason — a button that both agreed with a model
 *  and rewrote the case would leave the history unable to say which of the
 *  two decided (FR-AUD-05). */
export function AgentPanel({
  kase,
  t,
  locale,
  capabilities,
  back,
}: {
  kase: Case;
  t: T;
  locale: Locale;
  /** Drawn from, never decided by: every endpoint re-checks (FR-RBAC-02). */
  capabilities: readonly string[];
  back: string;
}) {
  const mayReview = capabilities.includes("agent_output.review");
  const needs = t("actions.needsCapability", { capability: "agent_output.review" });

  return (
    <div className="flex flex-col gap-5">
      <Note tone="accent">{t("caseDetail.agentDisclaimer")}</Note>

      {/* On-demand triage and investigation (FR-AI-01, FR-AI-02). Both are
          re-runnable: each run is its own invocation with its own cost and
          review decision, so a second one after a re-capture is a new
          question rather than an overwrite. */}
      <Card>
        <CardHead title={t("caseDetail.runAgent")} caption={t("caseDetail.runAgentHint")} dense />
        <CardBody className="flex flex-wrap items-center gap-1.5 px-4 py-3.5">
          <ActionButton
            action={runTriageAction}
            fields={{ caseId: kase.id }}
            locale={locale}
            back={back}
            label={t("caseDetail.runTriage")}
            disabled={!mayReview}
            title={mayReview ? undefined : needs}
          />
          <ActionButton
            action={runInvestigationAction}
            fields={{ caseId: kase.id }}
            locale={locale}
            back={back}
            label={t("caseDetail.runInvestigation")}
            disabled={!mayReview}
            title={mayReview ? undefined : needs}
          />
        </CardBody>
      </Card>

      {!kase.agentRuns.length ? (
        <Card>
          <CardBody className="px-5 py-10 text-center">
            <p className="display text-title text-ink-2">
              {kase.agentEnrichmentMissing
                ? locale === "ar"
                  ? "لا يوجد إثراء من الوكلاء لهذه الحالة"
                  : "No agent enrichment for this case"
                : t("common.noResults")}
            </p>
            {kase.agentEnrichmentMissing ? (
              <p className="mx-auto mt-2 max-w-[56ch] text-ui text-ink-3">
                {t("health.fallbackNote")}
              </p>
            ) : null}
          </CardBody>
        </Card>
      ) : null}

      {kase.agentRuns.map((run) => {
        /* `outcome` is absent on older rows, which were all valid output —
           the field was added when the failure paths were. */
        const produced = (run.outcome ?? "ok") === "ok";
        const reviewable = produced && run.reviewed === "pending";

        return (
        <Card key={run.id}>
          <CardHead
            title={run.kind === "triage" ? t("caseDetail.agentTriage") : t("caseDetail.agentInvestigation")}
            caption={`${t("caseDetail.confidence")} ${lri(run.confidence.toFixed(2))} · ${fsi(fmtDateTime(run.ranAt, locale))}`}
            trailing={
              <span className="flex items-center gap-1.5">
                {/* FR-AI: synthetic output is labelled as such, so nothing in
                    a demo is mistaken for a live model's answer. */}
                {run.synthetic ? (
                  <span className="inline-flex items-center rounded-sm border border-border bg-sunken px-1.5 py-0.5 text-micro font-semibold uppercase tracking-wider text-ink-3">
                    {t("caseDetail.synthetic")}
                  </span>
                ) : null}
                <span
                  className={cn(
                    "inline-flex items-center rounded-sm border px-1.5 py-0.5 text-meta font-medium",
                    run.reviewed === "accepted"
                      ? "border-ok/30 bg-ok-subtle text-ok-ink"
                      : run.reviewed === "rejected"
                        ? "border-crit/30 bg-crit-subtle text-crit-ink"
                        : "border-accent-border bg-accent-subtle text-accent-text",
                  )}
                >
                  {run.reviewed === "accepted"
                    ? t("caseDetail.reviewAccepted")
                    : run.reviewed === "rejected"
                      ? t("caseDetail.reviewRejected")
                      : t("caseDetail.reviewPending")}
                </span>
              </span>
            }
          />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            {!produced ? (
              <Note tone="warn">{t(OUTCOME_NOTE[run.outcome as keyof typeof OUTCOME_NOTE])}</Note>
            ) : null}

            {run.proposal ? (
              <dl className="flex flex-col rounded-sm border border-border bg-sunken px-3 py-1">
                {run.proposal.abuseType ? (
                  <DataRow label={t("abuse.label")}>{t(`abuse.${run.proposal.abuseType}`)}</DataRow>
                ) : null}
                {run.proposal.severity ? (
                  <DataRow label={t("severity.label")}>{t(`severity.${run.proposal.severity}`)}</DataRow>
                ) : null}
              </dl>
            ) : null}

            <ul className="flex flex-col gap-3">
              {run.claims.map((claim, i) => (
                <li key={i} className="flex flex-col gap-1.5">
                  <p className="flex gap-2 text-ui leading-relaxed text-ink">
                    <span
                      className={cn(
                        "mt-[3px] inline-flex h-[17px] shrink-0 items-center rounded-xs border px-1 text-micro font-bold uppercase tracking-wider",
                        claim.kind === "fact"
                          ? "border-ok/35 bg-ok-subtle text-ok-ink"
                          : "border-med/40 bg-med-subtle text-med-ink",
                      )}
                    >
                      {claim.kind === "fact" ? t("caseDetail.fact") : t("caseDetail.inference")}
                    </span>
                    <span>{locale === "ar" ? claim.textAr : claim.text}</span>
                  </p>
                  {claim.cites.length ? (
                    <p className="flex flex-wrap items-center gap-1.5 ps-[46px]">
                      <span className="label">{t("caseDetail.citesEvidence")}</span>
                      {claim.cites.map((id) => (
                        <span
                          key={id}
                          className="ident rounded-xs border border-border bg-sunken px-1 py-px text-micro text-ink-2"
                        >
                          {id}
                        </span>
                      ))}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>

            {run.nextSteps?.length ? (
              <div className="border-t border-border pt-3">
                <p className="label mb-2">{t("caseDetail.summary")}</p>
                <ol className="flex flex-col gap-1.5">
                  {run.nextSteps.map((s, i) => (
                    <li key={i} className="flex gap-2 text-ui leading-relaxed text-ink-2">
                      <span className="num shrink-0 text-ink-3">{i + 1}.</span>
                      <span>{locale === "ar" ? s.textAr : s.text}</span>
                    </li>
                  ))}
                </ol>
              </div>
            ) : null}

            {/* Per-invocation audit record. Shown inline because the cost
                and provenance of agent output is part of the product. */}
            <Disclosure summary={t("caseDetail.agents")}>
              <dl className="flex flex-col rounded-sm border border-border bg-sunken px-3 py-1">
                <DataRow label={t("caseDetail.model")} mono>{run.model}</DataRow>
                <DataRow label={t("caseDetail.promptVersion")} mono>{run.promptTemplate}</DataRow>
                <DataRow label={t("caseDetail.tokens")}>
                  <Num>
                    {fmtNum(run.tokensIn, locale)} → {fmtNum(run.tokensOut, locale)}
                  </Num>
                </DataRow>
                <DataRow label={t("caseDetail.latency")}>
                  <span className="num">{fmtNum(run.latencyMs / 1000, locale, { maximumFractionDigits: 1 })}s</span>
                </DataRow>
                <DataRow label={t("caseDetail.cost")}>
                  <span className="num">${run.costUsd.toFixed(4)}</span>
                </DataRow>
              </dl>
              <Note tone="neutral">{t("caseDetail.rejectionRecorded")}</Note>
            </Disclosure>

            {/* The FR-AI-12 decision, or the record of it once taken.
                Accept is a one-control form — agreement needs no words.
                Reject opens a panel, because the note is the thing the
                evaluation set learns from and is the reason the rejection
                is worth recording at all. */}
            {reviewable ? (
              <div className="flex flex-wrap items-center gap-1.5 border-t border-border pt-3.5">
                <ActionButton
                  action={acceptProposalAction}
                  fields={{ invocationId: run.id }}
                  locale={locale}
                  back={back}
                  label={t("caseDetail.acceptProposal")}
                  variant="primary"
                  disabled={!mayReview}
                  title={mayReview ? undefined : needs}
                />
                {mayReview ? (
                  <ActionLink href={`${back}?act=proposal&id=${encodeURIComponent(run.id)}`} variant="danger">
                    {t("caseDetail.rejectProposal")}
                  </ActionLink>
                ) : null}
                <span className="ps-1 text-meta text-ink-3">
                  {mayReview ? t("caseDetail.reviewScope") : needs}
                </span>
              </div>
            ) : run.reviewed !== "pending" ? (
              <div className="flex flex-col gap-1 border-t border-border pt-3.5">
                <p className="text-body text-ink-2">
                  {run.reviewed === "accepted"
                    ? t("caseDetail.reviewAccepted")
                    : t("caseDetail.reviewRejected")}
                  {run.reviewedBy ? ` · ${run.reviewedBy}` : ""}
                </p>
                {run.reviewNote ? (
                  <p className="border-s-2 border-s-border ps-2 text-body leading-snug text-ink-2">
                    {run.reviewNote}
                  </p>
                ) : null}
              </div>
            ) : null}
          </CardBody>
        </Card>
        );
      })}
    </div>
  );
}

/** Append-only case history. Human, agent and system actors are visually
 *  distinct — FR-AUD-05 requires that an automated action is never
 *  mistakable for a human decision. */
export function HistoryPanel({ kase, t, locale }: { kase: Case; t: T; locale: Locale }) {
  return (
    <Card>
      <CardHead title={t("caseDetail.history")} caption={`${kase.events.length} ${t("common.results")}`} dense />
      <CardBody className="px-4 py-4">
        <ol className="flex flex-col">
          {[...kase.events].reverse().map((e, i, arr) => (
            <li key={e.id} className="relative flex gap-3 ps-0">
              {/* Spine */}
              <span className="relative flex w-5 shrink-0 flex-col items-center">
                <span
                  aria-hidden
                  className={cn(
                    "mt-1 inline-flex size-[13px] shrink-0 items-center justify-center rounded-full border-2 bg-surface",
                    e.actorKind === "user"
                      ? "border-accent"
                      : e.actorKind === "agent"
                        ? "border-med"
                        : "border-border-strong",
                  )}
                />
                {i < arr.length - 1 ? (
                  <span aria-hidden className="w-px flex-1 bg-line" />
                ) : null}
              </span>

              <span className={cn("flex min-w-0 flex-col gap-0.5", i < arr.length - 1 && "pb-4")}>
                <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                  <span className="text-ui leading-snug text-ink">
                    {locale === "ar" ? e.actionAr : e.action}
                  </span>
                  {e.to ? <StateTransition from={e.from} to={e.to} t={t} /> : null}
                </span>
                <span className="flex flex-wrap items-center gap-x-2 text-meta text-ink-3">
                  <span
                    className={cn(
                      "font-medium",
                      e.actorKind === "user"
                        ? "text-accent-text"
                        : e.actorKind === "agent"
                          ? "text-med-ink"
                          : "text-ink-3",
                    )}
                  >
                    {e.actor}
                  </span>
                  <span aria-hidden>·</span>
                  <span className="date">{fmtDateTime(e.at, locale)}</span>
                  {e.actorKind !== "user" ? (
                    <span className="rounded-xs border border-border px-1 py-px text-micro font-semibold uppercase tracking-wider">
                      {e.actorKind === "agent" ? t("caseDetail.agentActor") : t("caseDetail.systemActor")}
                    </span>
                  ) : null}
                </span>
                {(locale === "ar" ? e.reasonAr : e.reason) ? (
                  <span className="mt-1 border-s-2 border-s-border ps-2 text-body leading-snug text-ink-2">
                    {locale === "ar" ? e.reasonAr : e.reason}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      </CardBody>
    </Card>
  );
}

function StateTransition({
  from,
  to,
  t,
}: {
  from?: Case["state"];
  to: Case["state"];
  t: T;
}) {
  return (
    <span className="inline-flex items-center gap-1 text-meta text-ink-3">
      {from ? (
        <>
          <span className="rounded-xs bg-sunken px-1 py-px">{t(`state.${from}`)}</span>
          <svg viewBox="0 0 16 16" aria-hidden className="size-2.5 rtl:-scale-x-100">
            <path d="M3 8h9M9 5l3 3-3 3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </>
      ) : null}
      <span className="rounded-xs bg-accent-subtle px-1 py-px font-medium text-accent-text">
        {t(`state.${to}`)}
      </span>
    </span>
  );
}
