import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  can,
  currentPrincipal,
  portalAssets,
  portalBrandAuthorisation,
} from "@/lib/data";
import { fmtDate } from "@/lib/format";
import { errorMessage } from "@/lib/formResult";
import {
  ActionLink,
  Context,
  Panel,
  Submit,
} from "@/components/domain/formShell";
import {
  Card,
  CardBody,
  CardHead,
  FieldLabel,
  Input,
  Note,
  SectionHead,
  cn,
} from "@/components/ui/primitives";
import { IconCheck } from "@/components/chrome/icons";
import {
  portalAddAssetAction,
  portalBrandAuthorisationAction,
} from "@/lib/portalActions";

/* The client's first-run checklist (FR-TEN-07).
 *
 * Where a verified registration lands. A client who has just signed up has a
 * tenant, an account, and — if the domain they typed was usable — one asset
 * already being watched. Three things stand between that and the product
 * working, and this screen is the list of them in the order they matter:
 *
 *   1. **A domain.** Already done for most arrivals, because the sign-up form
 *      asked. Shown as complete rather than hidden, so the list reads as a
 *      sequence that is partly finished rather than as three demands.
 *   2. **Authority to act** (FR-TEN-06). The step that unblocks takedown
 *      submission. Stated as something to complete, not as an error: it is the
 *      order things happen in. Detection and evidence run without it; filing
 *      against a brand does not, because we cannot act on a brand we cannot
 *      show we were authorised to represent.
 *   3. **Waiting.** Named as a step because it is one. The first scan is
 *      scheduled rather than immediate, and a client who does not know that
 *      reads an empty dashboard as a broken product.
 *
 * Each step that can be done here is a plain form posting to a server action,
 * with the panel state in the URL (`?act=`), which is the write-path
 * convention the rest of the product uses. Nothing on this screen is a wizard
 * that has to be finished in order — a client who wants to go straight to
 * their dashboard can, and this stays reachable from the portal settings
 * screen until every step is done.
 */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. */
export const instant = false;

export default async function PortalOnboarding({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  searchParams: Promise<{
    act?: string;
    value?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  const query = await searchParams;
  const t = makeT(locale);
  const back = `/${locale}/portal/onboarding`;
  const error = errorMessage(locale, query, t("actions.failed"));
  const panel = query.act;

  const [principal, assets, authorisation, mayManage] = await Promise.all([
    currentPrincipal(),
    portalAssets(),
    portalBrandAuthorisation(),
    can("asset.manage_own"),
  ]);

  const monitored = assets.monitored.filter((a) => a.isActive);
  const steps = {
    asset: monitored.length > 0,
    authorisation: authorisation.maySubmitTakedowns,
  };
  const done = Object.values(steps).filter(Boolean).length;
  const total = Object.keys(steps).length;

  return (
    <div className="flex flex-col gap-5">
      <Context locale={locale} back={back} />

      <SectionHead
        title={t("onboarding.title")}
        caption={t("onboarding.subtitle", {
          organisation:
            (locale === "ar" ? principal.tenant?.nameAr : principal.tenant?.name) ?? "",
        })}
        trailing={
          <span className="num text-body text-ink-3">
            {t("onboarding.progress", { done, total })}
          </span>
        }
      />

      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {/* ── 1. Something to watch ──────────────────────────────────────── */}
      <Step
        index={1}
        done={steps.asset}
        title={t("onboarding.assetTitle")}
        body={t("onboarding.assetBody")}
        t={t}
      >
        {monitored.length > 0 ? (
          <ul className="flex flex-col gap-1.5">
            {monitored.map((asset) => (
              <li key={asset.id} className="flex items-center gap-2 text-body text-ink">
                <IconCheck className="size-3.5 shrink-0 text-ok" />
                <span className="ident min-w-0 truncate">{asset.normalisedValue}</span>
                <span className="text-meta text-ink-3">
                  {t(`admin.assetTypes.${asset.assetType}`)}
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {mayManage ? (
          <ActionLink
            href={`${back}?act=asset`}
            variant={steps.asset ? "default" : "primary"}
          >
            {steps.asset ? t("onboarding.assetAddMore") : t("onboarding.assetAdd")}
          </ActionLink>
        ) : (
          <Note tone="neutral">{t("onboarding.needsAdmin")}</Note>
        )}
      </Step>

      {panel === "asset" ? (
        <Panel
          title={t("onboarding.assetAdd")}
          hint={t("onboarding.assetPanelHint")}
          closeHref={back}
          t={t}
          error={error}
        >
          <form action={portalAddAssetAction} className="flex flex-col gap-4">
            <input type="hidden" name="locale" value={locale} />
            <input type="hidden" name="return" value={back} />
            <input type="hidden" name="assetType" value="domain" />

            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("onboarding.domainLabel")}</FieldLabel>
              <Input
                name="value"
                value={query.value}
                required
                mono
                placeholder="example.com"
              />
              <p className="text-meta leading-snug text-ink-3">
                {t("onboarding.domainHint")}
              </p>
            </div>

            <Submit label={t("onboarding.assetAdd")} t={t} closeHref={back} />
          </form>
        </Panel>
      ) : null}

      {/* ── 2. Authority to act (FR-TEN-06) ────────────────────────────── */}
      <Step
        index={2}
        done={steps.authorisation}
        title={t("onboarding.authTitle")}
        body={t("onboarding.authBody")}
        t={t}
      >
        {authorisation.recorded ? (
          <dl className="flex flex-col gap-1 text-body">
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-ink-3">{t("admin.authorisingParty")}</dt>
              <dd className="text-ink">
                {(locale === "ar" && authorisation.authorisingPartyAr) ||
                  authorisation.authorisingParty}
              </dd>
            </div>
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-ink-3">{t("admin.authorisationDocument")}</dt>
              <dd className="text-ink">{authorisation.documentName}</dd>
            </div>
            {authorisation.expiresAt ? (
              <div className="flex flex-wrap gap-x-2">
                <dt className="text-ink-3">{t("admin.expires")}</dt>
                <dd className="text-ink">
                  {fmtDate(authorisation.expiresAt, locale)}
                </dd>
              </div>
            ) : null}
          </dl>
        ) : null}

        {/* An expired record is recorded and not valid, which is a different
            state from both "none" and "done" — the question asked at
            submission is whether this was authorised *on that date*. */}
        {authorisation.recorded && !authorisation.valid ? (
          <Note tone="warn">{t("onboarding.authExpired")}</Note>
        ) : null}

        {mayManage ? (
          <ActionLink
            href={`${back}?act=authorisation`}
            variant={steps.authorisation ? "default" : "primary"}
          >
            {authorisation.recorded
              ? t("onboarding.authReplace")
              : t("onboarding.authAdd")}
          </ActionLink>
        ) : (
          <Note tone="neutral">{t("onboarding.needsAdmin")}</Note>
        )}
      </Step>

      {panel === "authorisation" ? (
        <Panel
          title={t("onboarding.authAdd")}
          hint={t("onboarding.authPanelHint")}
          closeHref={back}
          t={t}
          error={error}
        >
          <form
            action={portalBrandAuthorisationAction}
            className="flex flex-col gap-4"
          >
            <input type="hidden" name="locale" value={locale} />
            <input type="hidden" name="return" value={back} />

            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("admin.authorisingParty")}</FieldLabel>
              <Input
                name="authorisingParty"
                required
                maxLength={160}
                placeholder={t("onboarding.authPartyHint")}
              />
            </div>

            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("admin.authorisationDocument")}</FieldLabel>
              <Input
                name="documentName"
                required
                maxLength={255}
                placeholder="brand-authorisation-2027.pdf"
              />
            </div>

            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("admin.documentHash")}</FieldLabel>
              <Input name="documentSha256" mono maxLength={64} pattern="[A-Fa-f0-9]{64}" />
              <p className="text-meta leading-snug text-ink-3">
                {t("onboarding.hashHint")}
              </p>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.effectiveFrom")}</FieldLabel>
                <Input name="effectiveFrom" type="date" required />
              </div>
              <div className="flex flex-col gap-1.5">
                <FieldLabel>{t("onboarding.expiresAt")}</FieldLabel>
                <Input name="expiresAt" type="date" />
              </div>
            </div>

            <Submit label={t("onboarding.authAdd")} t={t} closeHref={back} />
          </form>
        </Panel>
      ) : null}

      {/* ── 3. What happens next ───────────────────────────────────────── */}
      <Step
        index={3}
        done={false}
        title={t("onboarding.waitTitle")}
        body={t("onboarding.waitBody")}
        t={t}
        neutral
      >
        <div className="flex flex-wrap gap-2">
          <Link
            href={`/${locale}/portal`}
            className="text-body font-medium text-accent-text hover:underline"
          >
            {t("onboarding.toDashboard")}
          </Link>
          <span aria-hidden className="text-border-strong">
            ·
          </span>
          <Link
            href={`/${locale}/portal/assets`}
            className="text-body font-medium text-accent-text hover:underline"
          >
            {t("onboarding.toAssets")}
          </Link>
        </div>
      </Step>
    </div>
  );
}

/** One row of the checklist.
 *
 * `neutral` is for the step that is not a task — "wait for the first scan" is
 * information, and drawing it as incomplete would make a finished checklist
 * impossible and read as a thing the client has failed to do.
 */
function Step({
  index,
  done,
  title,
  body,
  t,
  neutral,
  children,
}: {
  index: number;
  done: boolean;
  title: string;
  body: string;
  t: (key: string, values?: Record<string, string | number>) => string;
  neutral?: boolean;
  children?: React.ReactNode;
}) {
  return (
    <Card className={cn(done && "border-ok/35")}>
      <CardHead
        title={title}
        caption={body}
        dense
        trailing={
          neutral ? null : (
            <span
              className={cn(
                "rounded-pill px-2 py-0.5 text-meta font-medium",
                done ? "bg-ok-subtle text-ok-ink" : "bg-inset text-ink-3",
              )}
            >
              {done ? t("onboarding.stepDone") : t("onboarding.stepTodo")}
            </span>
          )
        }
      />
      <CardBody className="flex flex-col gap-3 px-5 py-4">
        <span
          aria-hidden
          className={cn(
            "num inline-flex size-6 items-center justify-center rounded-sm text-meta font-medium",
            done ? "bg-ok text-on-accent" : "bg-inset text-ink-3",
          )}
        >
          {index}
        </span>
        {children}
      </CardBody>
    </Card>
  );
}
