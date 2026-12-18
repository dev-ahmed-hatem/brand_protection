import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type { MonitoredAsset } from "@/lib/data";
import type { ScanCandidate, ScanRun, Tenant } from "@/lib/types";
import { fmtDateTime, fmtDuration, fmtNum, lri } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DateText,
  FieldLabel,
  Note,
  Num,
  Select,
  StatTile,
  StatusPill,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import {
  recaptureAction,
  runScanAction,
  runSocialScanAction,
} from "@/lib/detectionActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Starting collection work for one client, and reading what it did.
 *
 * The operations screen had two "Run now" buttons that posted nowhere: one
 * in the header and one per tenant row. Only the second of those could ever
 * have worked — a scan belongs to a client, spends that client's feed budget
 * and is recorded against that client's audit chain, so there is no
 * cross-tenant form of it and the header control is gone rather than wired.
 *
 * Both triggers are panels rather than one-press buttons, and not because
 * they need a reason typed. They need *context*: a manual scan runs inline
 * while the operator waits, which is why it asks how much of the permutation
 * space to generate, and a re-capture only stores what materially changed,
 * which is the half people assume is the other way round. A button with a
 * confirm dialog would have carried neither.
 *
 * The outcome of a scan is a run id in the URL and `ScanResult` reads it back
 * from the API. Nothing on this screen remembers anything.
 *
 * Nothing here authorises anything. `asset.configure` is re-checked on both
 * calls, and both are refused while a scheduled pass holds the client's lock
 * (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

/** The asset types a scan actually sweeps.
 *
 *  `run_scan` filters to these three, so offering a social handle or an
 *  executive name in the picker would produce a scan of zero assets that
 *  reported success — the worst possible answer. */
const SCANNED_TYPES = ["domain", "brand_term", "email_domain"];

/** The asset types a *social* pass sweeps.
 *
 *  The mirror image of the list above, and the reason `brand_term` is in both:
 *  it is the only asset that produces candidates on every channel, and the one
 *  a client is most likely to have. A domain is useless here — there is no
 *  handle to generate from `stcpay.com.sa` that is not already generated from
 *  the term — and a handle is useless to a domain sweep. */
const SOCIAL_TYPES = ["brand_term", "social_handle", "executive", "app_identifier"];

/** Handle budgets offered for a manual platform sweep.
 *
 *  Smaller than the permutation caps above, and bounded by something else
 *  entirely. A permutation cap trades *time*: 500 RDAP lookups is eight
 *  minutes against registries that allow sixty a minute. A handle cap trades
 *  *tomorrow*: a YouTube key allows a hundred searches a day and Google
 *  Programmable Search a hundred queries, so a sweep of 60 today is monitoring
 *  you no longer have this evening. The server's ceiling is 60 and it explains
 *  itself. */
const HANDLE_CAPS = ["10", "25", "60"] as const;

/** Permutation budgets offered for a manual scan.
 *
 *  Not a free number field. The generator is deterministic and ordered by
 *  class priority (FR-DOM-03), so a cap is not "a worse scan" but "fewer
 *  permutation classes" — combosquats and homoglyphs first, bitsquats last.
 *  Three named choices make that a decision about coverage rather than a
 *  number somebody guesses. The server's own ceiling is 500 and it says why. */
const CAPS = ["25", "100", "300"] as const;

/** How many rejected candidates to show per reason in a run's result.
 *
 *  The counts are the breakdown's job. These rows exist to show what the
 *  rejected values looked like, and three of each does that without burying
 *  the findings under a page of identical "not registered". */
const EXAMPLES_PER_REASON = 3;

export function RunScanPanel({
  tenant,
  assets,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenant: Tenant;
  assets: MonitoredAsset[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";
  const eligible = assets.filter(
    (a) => a.isActive && SCANNED_TYPES.includes(a.assetType),
  );

  return (
    <Panel
      title={t("operations.scanTitle", { client: ar ? tenant.nameAr : tenant.name })}
      hint={t("operations.scanHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      {eligible.length === 0 ? (
        /* A scan of nothing succeeds, which is the misleading part: the run
           row says `succeeded`, zero assets checked, and reads as a clean
           pass. Say it before the press rather than after. */
        <Note tone="warn">{t("operations.scanNoAssets")}</Note>
      ) : (
        <form action={runScanAction} className="flex flex-col gap-4">
          <Context locale={locale} back={back} />
          <input type="hidden" name="tenantId" value={tenant.id} />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("operations.scanScopeHint")}>
                {t("operations.scanScope")}
              </FieldLabel>
              <Select
                name="assetId"
                value=""
                options={[
                  {
                    value: "",
                    label: t("operations.scanAllAssets", {
                      n: fmtNum(eligible.length, locale),
                    }),
                  },
                  ...eligible.map((a) => ({
                    value: a.id,
                    label: `${ar ? a.labelAr || a.label : a.label} · ${a.value}`,
                  })),
                ]}
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("operations.scanCapHint")}>
                {t("operations.scanCap")}
              </FieldLabel>
              {/* Posted as the string it was chosen as. `Number("")` is 0,
                  and 0 is the one value the endpoint used to read as "no cap
                  given" and answer by running the full configured cap
                  inline. */}
              <Select
                name="cap"
                value={CAPS[0]}
                options={CAPS.map((cap) => ({
                  value: cap,
                  label: t("operations.scanCapOption", { n: lri(cap) }),
                }))}
              />
            </label>
          </div>

          {/* The two things an operator does not expect. */}
          <Note tone="accent">{t("operations.scanInlineHint")}</Note>
          <Note tone="neutral">{t("operations.scanPriorityHint")}</Note>

          <Submit label={t("operations.runNow")} t={t} closeHref={closeHref} />
        </form>
      )}
    </Panel>
  );
}

/**
 * Sweep one client's social platforms, app stores and marketplaces.
 *
 * A separate panel from `RunScanPanel` rather than a mode of it, because
 * almost nothing about the two decisions is the same. Different assets
 * (`SOCIAL_TYPES`, not `SCANNED_TYPES`), a different budget — quota per day
 * rather than lookups per minute — a different lock on the server, and a
 * different thing to warn about before the press.
 *
 * The warning that matters is coverage. "Social monitoring" is not one
 * capability: only YouTube and the Apple App Store offer a public search by
 * name, four more platforms are reachable only through an official web search
 * scoped to each site, and Instagram and X need credentials that may never
 * arrive. An operator who presses this expecting six platforms and gets two
 * has been misled by the screen, so the screen says so first (FR-SOC-08). The
 * connector screen carries the per-platform detail.
 *
 * The platform picker defaults to *every platform we can reach* rather than to
 * a list: an empty value reaches the server as "whichever ones you can
 * actually reach", read from the capability matrix, where naming them all here
 * would hard-code a list that goes stale the moment a credential changes.
 */
export function RunSocialScanPanel({
  tenant,
  assets,
  platforms,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenant: Tenant;
  assets: MonitoredAsset[];
  platforms: string[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";
  const eligible = assets.filter(
    (a) => a.isActive && SOCIAL_TYPES.includes(a.assetType),
  );

  return (
    <Panel
      title={t("operations.socialTitle", { client: ar ? tenant.nameAr : tenant.name })}
      hint={t("operations.socialHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      {eligible.length === 0 ? (
        /* Same reasoning as the domain panel: a sweep of nothing records
           `succeeded`, zero assets checked, and reads as a clean pass. */
        <Note tone="warn">{t("operations.socialNoAssets")}</Note>
      ) : (
        <form action={runSocialScanAction} className="flex flex-col gap-4">
          <Context locale={locale} back={back} />
          <input type="hidden" name="tenantId" value={tenant.id} />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("operations.scanScopeHint")}>
                {t("operations.scanScope")}
              </FieldLabel>
              <Select
                name="assetId"
                value=""
                options={[
                  {
                    value: "",
                    label: t("operations.scanAllAssets", {
                      n: fmtNum(eligible.length, locale),
                    }),
                  },
                  ...eligible.map((a) => ({
                    value: a.id,
                    label: `${ar ? a.labelAr || a.label : a.label} · ${a.value}`,
                  })),
                ]}
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("operations.socialPlatformHint")}>
                {t("operations.socialPlatform")}
              </FieldLabel>
              <Select
                name="platform"
                value=""
                options={[
                  { value: "", label: t("operations.socialAllPlatforms") },
                  ...platforms.map((p) => ({
                    value: p,
                    label: t(`platforms.${p}`),
                  })),
                ]}
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <FieldLabel hint={t("operations.socialCapHint")}>
                {t("operations.socialCap")}
              </FieldLabel>
              {/* Posted as the string it was chosen as, for the same reason
                  the permutation cap is: `Number("")` is 0, and 0 would read
                  as "no cap given". */}
              <Select
                name="handleCap"
                value={HANDLE_CAPS[0]}
                options={HANDLE_CAPS.map((cap) => ({
                  value: cap,
                  label: t("operations.socialCapOption", { n: lri(cap) }),
                }))}
              />
            </label>
          </div>

          {/* Coverage before cost. An operator who does not know which
              platforms are reachable cannot read the result. */}
          <Note tone="warn">{t("operations.socialCoverageHint")}</Note>
          <Note tone="accent">{t("operations.socialQuotaHint")}</Note>

          <Submit label={t("operations.runSocialNow")} t={t} closeHref={closeHref} />
        </form>
      )}
    </Panel>
  );
}

/**
 * Re-capture a client's open cases (FR-CAP-07).
 *
 * The panel exists for one sentence: a re-capture is not a fresh evidence set
 * for every open case. Captures are taken on a schedule and *kept* only when
 * the perceptual hash moved far enough to mean the page actually changed —
 * which is what stops evidence storage growing without bound, and is the
 * opposite of what "re-capture everything" sounds like it does.
 *
 * There is no threshold control and there should not be. A capture retained
 * because somebody relaxed a threshold by hand is evidence nobody can rely
 * on afterwards.
 */
export function RecapturePanel({
  tenant,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenant: Tenant;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  const ar = locale === "ar";

  return (
    <Panel
      title={t("operations.recaptureTitle", {
        client: ar ? tenant.nameAr : tenant.name,
      })}
      hint={t("operations.recaptureHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={recaptureAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenant.id} />

        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <span className="flex items-center gap-2">
            <span className="label">{t("cases.tenant")}</span>
            <span className="flex items-center gap-1.5">
              <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
              <span className="text-body text-ink">{tenant.shortName}</span>
            </span>
          </span>
          <span className="flex items-center gap-2">
            <span className="label">{t("dashboard.openCases")}</span>
            <Num className="text-body font-medium text-ink">
              {fmtNum(tenant.openCases, locale)}
            </Num>
          </span>
        </div>

        {/* The part that reads backwards until it is said out loud. */}
        <Note tone="accent">{t("operations.recaptureRetainHint")}</Note>
        <Note tone="neutral">{t("operations.recaptureScheduleHint")}</Note>

        <Submit label={t("operations.recaptureAction")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Reading a run back ────────────────────────────────────────────────── */

const RUN_TONE = {
  succeeded: "ok",
  running: "info",
  partial: "warn",
  failed: "bad",
} as const;

/**
 * What one scan did, read from the run rather than remembered.
 *
 * The headline numbers are the run's own. The rejection table is built from
 * the candidate rows, and says so when it is a slice of them rather than all
 * — a breakdown that silently described the first two hundred of a thousand
 * would be worse than none.
 *
 * Rejections are the body of this card on purpose. A permutation sweep raises
 * findings on a handful of candidates and rejects the rest, so "candidates:
 * 300, new cases: 0" reads as a broken scan until the reasons are visible:
 * 280 unregistered, 15 below the raise threshold, 5 allowlisted. That is a
 * working scan describing a quiet day.
 *
 * **New cases are not the same as findings, and the tile says the narrower
 * thing.** `findingsRaised` on the run counts cases the pass *opened*; a
 * repeat detection attaches a new finding to the case it already has
 * (AC-M1-05, and a closed one reopens rather than duplicating, FR-CASE-07).
 * So a run that produced five findings against five open cases reports zero,
 * correctly — and a tile labelled "findings raised" above five rows tagged as
 * findings would have read as a contradiction. The authoritative counts are
 * the run's and are tiles; everything derived from the candidate rows sits
 * under one caption that says when those rows are a slice.
 */
export function ScanResult({
  run,
  tenant,
  candidates,
  total,
  t,
  locale,
  base,
}: {
  run: ScanRun;
  tenant: Tenant | undefined;
  candidates: ScanCandidate[];
  total: number;
  t: T;
  locale: Locale;
  base: string;
}) {
  const rejected = candidates.filter((c) => c.rejectedReason);
  const raised = candidates.filter((c) => c.raised);

  /* Counted over the rows actually read, which is all of them unless the run
     produced more than the page size. The caption says which. */
  const byReason = new Map<string, number>();
  for (const c of rejected) {
    const reason = c.rejectedReason!;
    byReason.set(reason, (byReason.get(reason) ?? 0) + 1);
  }
  const breakdown = [...byReason.entries()].sort((a, b) => b[1] - a[1]);
  const partial = candidates.length < total;

  /* Every finding, then a few examples of each rejection reason.
     A capped sweep rejects nearly everything for one reason, so listing the
     rejections in full means forty identical rows of "not registered" below
     the five rows anybody opened this for. The counts are already above, in
     the breakdown; what the rows add is what the rejected values actually
     looked like, and three of each carries that. Taken in breakdown order so
     the commonest reason leads, matching the list above it. */
  const examples = breakdown.flatMap(([reason]) =>
    rejected.filter((c) => c.rejectedReason === reason).slice(0, EXAMPLES_PER_REASON),
  );
  const shown = [...raised, ...examples];

  return (
    <Card className="border-accent-border">
      <CardHead
        title={t("operations.scanResult")}
        caption={t("operations.scanResultHint")}
        dense
        trailing={
          <div className="flex flex-wrap items-center gap-3">
            <StatusPill tone={RUN_TONE[run.status]} label={t(`health.${run.status}`)} />
            <Link
              href={base}
              className="text-body font-medium text-ink-3 hover:text-ink hover:underline"
            >
              {t("actions.close")}
            </Link>
          </div>
        }
      />

      <CardBody className="flex flex-col gap-4 px-5 py-4">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          {tenant ? (
            <span className="flex items-center gap-1.5">
              <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
              <span className="text-body text-ink">{tenant.shortName}</span>
            </span>
          ) : null}
          <span className="flex items-center gap-1.5">
            <span className="label">{t("health.trigger")}</span>
            <Tag tone="accent">{t(`health.${run.trigger}`)}</Tag>
          </span>
          <span className="flex items-center gap-1.5">
            <span className="label">{t("findings.source")}</span>
            <span className="text-body text-ink-2">{t(`findings.sources.${run.source}`)}</span>
          </span>
          {/* The implementation in force, so a clean run cannot imply a live
              upstream feed. Same reason the health screen names the broker. */}
          <span className="flex items-center gap-1.5">
            <span className="label">{t("operations.provider")}</span>
            <span className="ident text-meta text-ink-2" dir="ltr">
              {run.provider}
            </span>
          </span>
          <span className="flex items-center gap-1.5">
            <span className="label">{t("operations.lastRun")}</span>
            <DateText className="text-meta text-ink-2">
              {fmtDateTime(run.startedAt, locale)}
            </DateText>
          </span>
        </div>

        <div className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile
            caption={t("health.assetsChecked")}
            value={fmtNum(run.assetsChecked, locale)}
          />
          <StatTile
            caption={t("health.candidates")}
            value={fmtNum(run.candidates, locale)}
          />
          {/* The run's own number, and it is the narrow one: cases this pass
              opened. A finding on a case that was already open is a finding
              and not a new case, and the hint is there because the tile
              reading 0 above a list of findings is otherwise read as a
              contradiction rather than as AC-M1-05 working. */}
          <StatTile
            caption={t("operations.newCases")}
            value={fmtNum(run.findingsRaised, locale)}
            hint={raised.length ? t("operations.newCasesHint") : undefined}
            tone={run.findingsRaised ? "accent" : "ink"}
            trailing={
              raised.length && tenant ? (
                <Link
                  href={`/${locale}/console/findings?tenant=${encodeURIComponent(tenant.id)}`}
                  className="text-body font-medium text-accent-text hover:underline"
                >
                  {t("operations.seeFindings")}
                </Link>
              ) : undefined
            }
          />
          <StatTile
            caption={t("health.duration")}
            value={fmtDuration(run.durationSec, locale)}
            hint={run.errors ? `${fmtNum(run.errors, locale)} ${t("operations.errors")}` : undefined}
            tone={run.errors ? "crit" : "ink"}
          />
        </div>

        {/* A run can be `partial` with real findings in it (FR-SCH-06): work
            is deferred, not dropped, so the failures are stated next to the
            findings rather than replacing them. */}
        {run.errorSummary ? (
          <Note tone="bad">
            <span className="whitespace-pre-line">{run.errorSummary}</span>
          </Note>
        ) : null}

        {/* Every number here is derived from the candidate rows, so they all
            sit under one caption — which says so when those rows are a slice
            of a larger run rather than all of it. */}
        {candidates.length ? (
          <div className="flex flex-col gap-2">
            <span className="label">
              {partial
                ? t("operations.outcomeOfSample", {
                    n: fmtNum(candidates.length, locale),
                    total: fmtNum(total, locale),
                  })
                : t("operations.outcomeBreakdown")}
            </span>
            <ul className="flex flex-wrap gap-x-5 gap-y-1.5">
              {raised.length ? (
                <li className="flex items-center gap-1.5">
                  <Num className="text-body font-medium text-accent-text">
                    {fmtNum(raised.length, locale)}
                  </Num>
                  <span className="text-body text-ink-2">
                    {t("operations.becameFindings")}
                  </span>
                </li>
              ) : null}
              {breakdown.map(([reason, count]) => (
                <li key={reason} className="flex items-center gap-1.5">
                  <Num className="text-body font-medium text-ink">
                    {fmtNum(count, locale)}
                  </Num>
                  <span className="text-body text-ink-2">
                    {t(`operations.rejects.${reason}`).toLowerCase()}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </CardBody>

      {candidates.length ? (
        <CardBody pad={false} className="border-t border-border-subtle px-2 py-2">
          <TableWrap minWidth="760px">
            <thead>
              <tr>
                <TH width="240px">{t("cases.identifier")}</TH>
                <TH width="140px" className="hidden md:table-cell">
                  {t("operations.permutationKind")}
                </TH>
                <TH width="110px">{t("state.label")}</TH>
                <TH>{t("admin.reason")}</TH>
              </tr>
            </thead>
            <tbody>
              {/* Raised first, then rejections. On a quiet run the raised
                  rows are the only ones anybody opened this for, and they
                  would otherwise be somewhere in the middle of three
                  hundred unregistered domains. */}
              {shown.map((c) => (
                <TR key={c.id}>
                  <TD>
                    {/* Never a link, and never the raw value as typed: this
                        is a candidate abusive host, and the evidence panel
                        follows the same rule. */}
                    <span className="ident truncate text-body text-ink" dir="ltr">
                      {c.normalisedValue}
                    </span>
                  </TD>
                  <TD className="hidden md:table-cell">
                    <span className="text-meta text-ink-3">
                      {c.permutationKind
                        ? t(`operations.permutationKinds.${c.permutationKind}`)
                        : "—"}
                    </span>
                  </TD>
                  <TD>
                    {c.raised ? (
                      <Tag tone="bad">{t("operations.findingTag")}</Tag>
                    ) : (
                      <Tag tone="neutral">{t("operations.rejectedTag")}</Tag>
                    )}
                  </TD>
                  <TD>
                    <span
                      className={cn(
                        "text-body leading-snug",
                        c.raised ? "text-ink-2" : "text-ink-3",
                      )}
                    >
                      {c.rejectedReason
                        ? (c.rejectedDetail ?? t(`operations.rejects.${c.rejectedReason}`))
                        : t("operations.findingReason")}
                    </span>
                  </TD>
                </TR>
              ))}
            </tbody>
          </TableWrap>
          {shown.length < total ? (
            <p className="label px-3 pt-2">
              {t("operations.showingCandidates", {
                n: fmtNum(shown.length, locale),
                total: fmtNum(total, locale),
                each: fmtNum(EXAMPLES_PER_REASON, locale),
              })}
            </p>
          ) : null}
        </CardBody>
      ) : null}
    </Card>
  );
}

/**
 * What a re-capture pass just did.
 *
 * Three integers and no durable row to read them from: a pass writes evidence
 * objects, not a run, so unlike a scan there is no id to link to. They arrive
 * in the query string and are rendered as a sentence about the press that
 * produced them — the same shape, and the same staleness on a reload, as the
 * refusal notes this convention already carries. `safeBack` strips the key, so
 * the next action on this screen does not inherit it.
 *
 * `retained` is the number worth reading. A pass that re-captured twelve cases
 * and retained one did not fail: it found that eleven of those pages had not
 * materially changed, which is the answer FR-CAP-07 exists to produce.
 */
export function RecaptureResult({
  counts,
  t,
  locale,
  base,
}: {
  counts: { considered: number; recaptured: number; retained: number };
  t: T;
  locale: Locale;
  base: string;
}) {
  return (
    <Note tone="good">
      <span className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span>
          {t("operations.recaptureResult", {
            considered: fmtNum(counts.considered, locale),
            recaptured: fmtNum(counts.recaptured, locale),
            retained: fmtNum(counts.retained, locale),
          })}
        </span>
        <Link href={base} className="font-medium underline hover:no-underline">
          {t("actions.close")}
        </Link>
      </span>
    </Note>
  );
}
