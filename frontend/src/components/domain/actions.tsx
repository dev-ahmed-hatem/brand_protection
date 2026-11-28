import Link from "next/link";
import type { Locale, T } from "@/i18n";
import type {
  Case,
  CaseStateOption,
  ProviderPlaybook,
  Severity,
  TakedownDraft,
} from "@/lib/types";
import { SEVERITY_ORDER } from "@/lib/types";
import { fmtNum } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  FieldLabel,
  Input,
  Note,
  Num,
  Select,
  Textarea,
} from "@/components/ui/primitives";
import {
  addCaseCommentAction,
  decideEscalationAction,
  draftTakedownAction,
  raiseEscalationAction,
  editDraftAction,
  escalateTakedownAction,
  markFalsePositiveAction,
  overrideSeverityAction,
  rejectTakedownAction,
  resolveReplyAction,
  transitionCaseAction,
} from "@/lib/caseActions";

/* ─────────────────────────────────────────────────────────────────────────
 * The controls that change something.
 *
 * Two shapes, and the choice between them is about whether the decision
 * needs words.
 *
 *  1. A decision that is complete in itself — approve, submit, assign to me,
 *     confirm removal — is an `ActionButton`: a one-control <form> posting
 *     straight to a server action.
 *
 *  2. A decision that carries a reason, a severity or a rewritten message is
 *     a panel, opened by a link that puts `?act=…` in the URL. The server
 *     renders the form; submitting posts it. No client state is involved,
 *     which is why it survives a reload, is linkable, and works with
 *     scripting off — the same property the sign-in flow is built around.
 *
 * The URL is the panel state deliberately. An approver who is interrupted
 * mid-rejection can come back to the link; a colleague can be sent it; and
 * an action refused by the server reopens the panel it came from with the
 * refusal stated beside the control, because the redirect carries both.
 *
 * Nothing here authorises anything. `disabled` and a missing button are
 * presentation: the endpoints re-check role, four-eyes and the state machine
 * on every call (FR-RBAC-02). Where a control is disabled, the reason is
 * stated in words rather than left to be guessed at.
 * ───────────────────────────────────────────────────────────────────────── */

/** The fields every action needs: the locale it was submitted in, and the
 *  page to return to. Neither is readable from a server action's own
 *  context — an action has no route params and no referrer it should trust. */
function Context({ locale, back }: { locale: Locale; back: string }) {
  return (
    <>
      <input type="hidden" name="locale" value={locale} />
      <input type="hidden" name="return" value={back} />
    </>
  );
}

/**
 * A single button that posts to a server action.
 *
 * `display: contents` on the form so it does not become a box in the middle
 * of a button row — the button itself is laid out by the row's flex,
 * exactly as it was before it had a form around it.
 */
export function ActionButton({
  action,
  fields,
  locale,
  back,
  label,
  variant = "default",
  size = "sm",
  disabled,
  title,
}: {
  action: (form: FormData) => Promise<void>;
  fields: Record<string, string>;
  locale: Locale;
  back: string;
  label: string;
  variant?: "default" | "primary" | "quiet" | "subtle" | "danger";
  size?: "sm" | "md" | "lg";
  disabled?: boolean;
  title?: string;
}) {
  return (
    <form action={action} className="contents">
      <Context locale={locale} back={back} />
      {Object.entries(fields).map(([name, value]) => (
        <input key={name} type="hidden" name={name} value={value} />
      ))}
      <Button type="submit" variant={variant} size={size} disabled={disabled} title={title}>
        {label}
      </Button>
    </form>
  );
}

/** Opens a panel by putting `?act=…` on the current page. */
export function ActionLink({
  children,
  href,
  variant = "default",
}: {
  children: React.ReactNode;
  href: string;
  variant?: "default" | "primary" | "danger";
}) {
  const tone = {
    default:
      "border-border bg-surface text-ink shadow-xs hover:border-border-strong hover:bg-sunken",
    primary: "border-transparent bg-accent text-white shadow-sm hover:bg-accent-hover",
    danger: "border-crit/30 bg-crit-subtle text-crit-ink hover:border-crit/60",
  }[variant];

  return (
    <Link
      href={href}
      className={cn(
        "tap press t-fast inline-flex h-7 items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border px-2.5 text-body font-medium",
        tone,
      )}
    >
      {children}
    </Link>
  );
}

/** The frame every panel shares: what is being decided, and a way out that
 *  is a link rather than a script, so Escape-by-Back works. */
function Panel({
  title,
  hint,
  closeHref,
  t,
  error,
  children,
}: {
  title: string;
  hint?: string;
  closeHref: string;
  t: T;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <Card className="border-accent-border">
      <CardHead
        title={title}
        caption={hint}
        dense
        trailing={
          <Link
            href={closeHref}
            className="text-body font-medium text-ink-3 hover:text-ink hover:underline"
          >
            {t("actions.close")}
          </Link>
        }
      />
      <CardBody className="flex flex-col gap-4 px-5 py-4">
        {error ? <Note tone="bad">{error}</Note> : null}
        {children}
      </CardBody>
    </Card>
  );
}

/** The row every panel ends with. */
function Submit({
  label,
  t,
  closeHref,
  variant = "primary",
}: {
  label: string;
  t: T;
  closeHref: string;
  variant?: "primary" | "danger";
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3.5">
      <Button type="submit" variant={variant}>
        {label}
      </Button>
      <Link
        href={closeHref}
        className="px-1 text-body font-medium text-ink-3 hover:text-ink hover:underline"
      >
        {t("common.cancel")}
      </Link>
    </div>
  );
}

/** A reason field. Separate because four panels need the identical one, and
 *  the hint — that it is read back in the client report — is the part that
 *  makes people write a usable sentence rather than "fp". */
function Reason({
  t,
  name = "reason",
  label,
  required = true,
  rows = 3,
  value,
}: {
  t: T;
  name?: string;
  label?: string;
  required?: boolean;
  rows?: number;
  value?: string;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <FieldLabel hint={t("actions.reasonHint")}>{label ?? t("actions.reason")}</FieldLabel>
      <Textarea name={name} rows={rows} required={required} value={value} maxLength={2000} />
    </label>
  );
}

/* ── Case panels ───────────────────────────────────────────────────────── */

/**
 * Move the case to another state.
 *
 * The options are `kase.stateOptions`, which the server computed from the
 * state machine — so this list is the legal moves from where the case
 * actually is, not a guess at them. A move the signed-in role may not make
 * is shown disabled with the capability named, because an analyst wondering
 * why "submitted" is missing learns nothing from its absence.
 *
 * A radio list rather than a select plus conditional reason box: which
 * states demand a reason is marked on each option, and one shared reason
 * field serves all of them. That needs no JavaScript to stay honest, and the
 * server refuses a close with no reason regardless.
 */
export function StatePanel({
  kase,
  capabilities,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  capabilities: string[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  /* Closing as a false positive is reachable from here as a bare transition,
     and it must not be: `mark_false_positive` also creates the suppression
     that stops the same non-finding coming back on the next scan
     (FR-AST-04), and a plain transition to the same state would not. So it
     is lifted out of the list and given its own control below. */
  const options = kase.stateOptions.filter(
    (option) => option.state !== "closed_false_positive",
  );
  const falsePositive = kase.stateOptions.some(
    (option) => option.state === "closed_false_positive",
  );

  return (
    <Panel
      title={t("actions.changeState")}
      hint={t("actions.changeStateHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      {options.length === 0 ? (
        <Note tone="neutral">{t("actions.noMoves")}</Note>
      ) : (
        <form action={transitionCaseAction} className="flex flex-col gap-4">
          <Context locale={locale} back={back} />
          <input type="hidden" name="caseId" value={kase.id} />

          <fieldset className="flex flex-col gap-1.5">
            <legend className="label mb-1">{t("actions.moveTo")}</legend>
            {options.map((option, index) => (
              <StateChoice
                key={option.state}
                option={option}
                first={index === 0}
                held={capabilities.includes(option.capability)}
                t={t}
              />
            ))}
          </fieldset>

          <Reason t={t} required={false} />
          <Submit label={t("actions.confirm")} t={t} closeHref={closeHref} />
        </form>
      )}

      {falsePositive ? (
        <div className="flex flex-col gap-2 border-t border-border pt-3.5">
          <Note tone="neutral">{t("actions.fpHasOwnControl")}</Note>
          <ActionLink href={`${closeHref}?act=fp`} variant="danger">
            {t("actions.fpOpen")}
          </ActionLink>
        </div>
      ) : null}
    </Panel>
  );
}

function StateChoice({
  option,
  first,
  held,
  t,
}: {
  option: CaseStateOption;
  first: boolean;
  held: boolean;
  t: T;
}) {
  return (
    <label
      className={cn(
        "flex flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-sm px-2 py-1.5",
        held ? "hover:bg-sunken" : "opacity-60",
      )}
    >
      <input
        type="radio"
        name="state"
        value={option.state}
        required
        disabled={!held}
        defaultChecked={first && held}
        className="accent-accent"
      />
      <span className="text-ui text-ink">{t(`state.${option.state}`)}</span>
      {option.reasonRequired ? (
        <span className="text-meta text-med-ink">{t("actions.reasonRequiredMark")}</span>
      ) : null}
      {held ? null : (
        <span className="text-meta text-ink-3">
          {t("actions.needsCapability", { capability: option.capability })}
        </span>
      )}
    </label>
  );
}

/** Override the computed severity (FR-SCORE-06). */
export function SeverityPanel({
  kase,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("caseDetail.overrideSeverity")}
      hint={t("actions.overrideHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={overrideSeverityAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="caseId" value={kase.id} />

        <label className="flex max-w-xs flex-col gap-1.5">
          <FieldLabel>{t("actions.newSeverity")}</FieldLabel>
          <Select
            name="severity"
            required
            value={kase.severity}
            options={SEVERITY_ORDER.map((severity: Severity) => ({
              value: severity,
              label: t(`severity.${severity}`),
            }))}
          />
        </label>

        <Reason t={t} />
        <Submit label={t("actions.confirm")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** Close as a false positive and suppress re-detection (FR-AST-04). */
export function FalsePositivePanel({
  kase,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.falsePositive")}
      hint={t("actions.falsePositiveHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={markFalsePositiveAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="caseId" value={kase.id} />

        <Reason t={t} />

        <label className="flex max-w-[12rem] flex-col gap-1.5">
          <FieldLabel hint={t("actions.suppressHint")}>{t("actions.suppressDays")}</FieldLabel>
          <Input name="suppressDays" inputMode="numeric" value="180" mono />
        </label>

        <Submit label={t("actions.falsePositive")} t={t} closeHref={closeHref} variant="danger" />
      </form>
    </Panel>
  );
}

/**
 * Comment on a case.
 *
 * Visibility is two radios rather than a default, because the two are
 * different acts: an internal note and a note the client reads in their
 * portal (FR-POR-07). A default would make the safer one a habit and the
 * other an accident, so neither is preselected beyond the internal one the
 * endpoint would assume anyway.
 */
export function CommentPanel({
  kase,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <form action={addCaseCommentAction} className="flex flex-col gap-3">
      <Context locale={locale} back={back} />
      <input type="hidden" name="caseId" value={kase.id} />
      {error ? <Note tone="bad">{error}</Note> : null}

      <label className="flex flex-col gap-1.5">
        <FieldLabel>{t("caseDetail.addComment")}</FieldLabel>
        <Textarea
          name="body"
          rows={3}
          required
          maxLength={4000}
          placeholder={t("actions.commentPlaceholder")}
        />
      </label>

      <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <legend className="label mb-1">{t("actions.visibility")}</legend>
        {(
          [
            ["internal", t("caseDetail.internalNote")],
            ["client_visible", t("caseDetail.clientVisible")],
          ] as const
        ).map(([value, label], index) => (
          <label key={value} className="flex items-baseline gap-1.5">
            <input
              type="radio"
              name="visibility"
              value={value}
              defaultChecked={index === 0}
              className="accent-accent"
            />
            <span className="text-body text-ink-2">{label}</span>
          </label>
        ))}
      </fieldset>

      <div className="flex items-center gap-2">
        <Button type="submit" size="sm" variant="primary">
          {t("actions.post")}
        </Button>
        {closeHref ? (
          <Link
            href={closeHref}
            className="px-1 text-body font-medium text-ink-3 hover:text-ink hover:underline"
          >
            {t("common.cancel")}
          </Link>
        ) : null}
      </div>
    </form>
  );
}

/* ── Takedown panels ───────────────────────────────────────────────────── */

/** Return a draft to its author. The reason is mandatory on the endpoint:
 *  a draft sent back with no explanation is rewritten by guesswork. */
export function RejectDraftPanel({
  takedown,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  takedown: TakedownDraft;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.returnToAuthor")}
      hint={t("actions.returnHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={rejectTakedownAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="takedownId" value={takedown.id} />
        <Reason t={t} />
        <Submit label={t("review.reject")} t={t} closeHref={closeHref} variant="danger" />
      </form>
    </Panel>
  );
}

/** Edit the wording of a draft before it goes for approval. */
export function ModifyDraftPanel({
  takedown,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  takedown: TakedownDraft;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.modifyDraft")}
      hint={`${t("caseDetail.provider")}: ${takedown.provider}`}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={editDraftAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="takedownId" value={takedown.id} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("actions.subject")}</FieldLabel>
          <Input name="subject" value={takedown.subject} required />
        </label>

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("actions.body")}</FieldLabel>
          <Textarea name="body" rows={12} value={takedown.body} required maxLength={20000} />
        </label>

        <Submit label={t("actions.saveDraft")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** Escalate a submission the provider has not acted on. */
export function EscalateTakedownPanel({
  takedown,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  takedown: TakedownDraft;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("takedowns.escalate")}
      hint={t("actions.escalateHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={escalateTakedownAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="takedownId" value={takedown.id} />
        <Reason t={t} required={false} />
        <Submit label={t("takedowns.escalate")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Escalation decision ───────────────────────────────────────────────── */

/**
 * Decide an identity-exploitation escalation (FR-ESC-04).
 *
 * All three outcomes in one form rather than three buttons, because the
 * middle one needs words: "proceed with changes" is only a decision once it
 * says what changed. The hold timer is shown by the caller — this is the
 * decision, not the countdown.
 */
export function EscalationDecisionPanel({
  escalationId,
  holdMinutes,
  proposedAction,
  outcome = "modified",
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  escalationId: string;
  holdMinutes: number;
  proposedAction: string;
  /** Which decision the control that opened this panel named, so the form
   *  starts on it rather than making the responder choose twice. */
  outcome?: "approved" | "modified" | "cancelled";
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.decide")}
      hint={proposedAction}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={decideEscalationAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="escalationId" value={escalationId} />

        <fieldset className="flex flex-col gap-1.5">
          <legend className="label mb-1">{t("actions.outcome")}</legend>
          {(
            [
              ["approved", t("actions.outcomeApproved")],
              ["modified", t("actions.outcomeModified")],
              ["cancelled", t("actions.outcomeCancelled")],
            ] as const
          ).map(([value, label]) => (
            <label
              key={value}
              className="flex items-baseline gap-2 rounded-sm px-2 py-1.5 hover:bg-sunken"
            >
              <input
                type="radio"
                name="outcome"
                value={value}
                required
                defaultChecked={value === outcome}
                className="accent-accent"
              />
              <span className="text-ui text-ink">{label}</span>
            </label>
          ))}
        </fieldset>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("actions.modificationHint")}>
            {t("actions.modification")}
          </FieldLabel>
          <Textarea name="modification" rows={2} maxLength={2000} />
        </label>

        <Reason t={t} name="note" label={t("actions.note")} required={false} rows={2} />

        <p className="text-meta text-ink-3">
          {t("admin.holdTimer")}: <Num>{fmtNum(holdMinutes, locale)}</Num>{" "}
          {locale === "ar" ? "دقيقة" : "min"}
        </p>

        <Submit label={t("actions.decide")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Inbound correspondence ────────────────────────────────────────────── */

/** The intents an analyst may read a provider reply as. `ambiguous` and
 *  `unclassified` are deliberately absent: those are where the message
 *  already is, and choosing them would resolve nothing. */
const INTENTS = [
  "acknowledgement",
  "removed",
  "rejected",
  "more_info",
  "remediation_confirmed",
  "auto_reply",
] as const;

/**
 * Say what an ambiguous provider reply meant (AC-M3-08).
 *
 * No default is preselected. The classifier declined to guess, and a
 * preselected radio would be this screen guessing on its behalf — with the
 * takedown's state as the consequence, since "content removed" and
 * "acknowledged receipt" move it to different places.
 */
export function InterpretReplyPanel({
  messageId,
  subject,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  messageId: string;
  subject: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.interpretReply")}
      hint={subject}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={resolveReplyAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="messageId" value={messageId} />

        <fieldset className="flex flex-col gap-1.5">
          <legend className="label mb-1">{t("actions.interpretation")}</legend>
          {INTENTS.map((intent) => (
            <label
              key={intent}
              className="flex items-baseline gap-2 rounded-sm px-2 py-1.5 hover:bg-sunken"
            >
              <input
                type="radio"
                name="intent"
                value={intent}
                required
                className="accent-accent"
              />
              <span className="text-ui text-ink">{t(`intent.${intent}`)}</span>
            </label>
          ))}
        </fieldset>

        <Reason
          t={t}
          name="note"
          label={t("actions.note")}
          required={false}
          rows={2}
        />

        <Note tone="accent">{t("actions.interpretHint")}</Note>
        <Submit label={t("actions.confirm")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Starting the two queues ───────────────────────────────────────────── */

/**
 * Draft a takedown for a confirmed case (FR-TKD, FR-AI-04).
 *
 * The first step of the approval workflow, and the only place it begins.
 * Leaving the playbook on "choose automatically" lets the service select by
 * abuse type and hosting state, which is the normal path; naming one is for
 * the case where an analyst knows the registrar's abuse desk answers and the
 * host's does not.
 *
 * The draft goes nowhere on its own. It lands in the approval queue, and an
 * approver who is not its author has to accept it before anything is sent —
 * which is the guarantee the product's own subtitle makes.
 */
export function DraftTakedownPanel({
  kase,
  playbooks,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  playbooks: ProviderPlaybook[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  /* Ordered by observed removal rate over the last 90 days, so the playbook
     that actually works sits at the top of the list rather than whichever
     was configured first. */
  const ranked = [...playbooks]
    .filter((p) => p.appliesTo.length === 0 || p.appliesTo.includes(kase.abuseType))
    .sort((a, b) => removalRate(b) - removalRate(a));

  return (
    <Panel
      title={t("caseDetail.draftTakedown")}
      hint={t("actions.draftTakedownHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={draftTakedownAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="caseId" value={kase.id} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("caseDetail.playbook")}</FieldLabel>
          <Select
            name="playbookId"
            options={[
              { value: "", label: t("actions.playbookAuto") },
              ...ranked.map((p) => ({
                value: p.id,
                label: `${
                  locale === "ar" ? p.providerAr || p.provider : p.provider
                } · ${t(`playbooks.kinds.${p.kind}`)}`,
              })),
            ]}
          />
        </label>

        <label className="flex items-baseline gap-2">
          <input
            type="checkbox"
            name="useAgent"
            value="1"
            defaultChecked
            className="accent-accent"
          />
          <span className="text-ui text-ink">{t("actions.useAgent")}</span>
        </label>

        <Note tone="accent">{t("actions.draftHint")}</Note>
        <Submit label={t("caseDetail.draftTakedown")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

function removalRate(p: ProviderPlaybook): number {
  return p.submitted90d ? p.removed90d / p.submitted90d : 0;
}

/**
 * Raise an identity-exploitation escalation (FR-ESC-01).
 *
 * Approver-only, and not a status change: it pages named response contacts,
 * out of hours if that is when it happens, and starts a timer that the
 * review queue counts down. So the proposed action is written here in full
 * rather than generated — it is the sentence somebody reads on a phone at
 * two in the morning and decides from.
 */
export function RaiseEscalationPanel({
  kase,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  kase: Case;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("actions.raiseEscalation")}
      hint={t("actions.raiseHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={raiseEscalationAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="caseId" value={kase.id} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("actions.proposedHint")}>
            {t("actions.proposedAction")}
          </FieldLabel>
          <Textarea name="proposedAction" rows={3} required maxLength={2000} />
        </label>

        <label className="flex max-w-[12rem] flex-col gap-1.5">
          <FieldLabel hint={t("actions.holdHint")}>{t("actions.holdMinutes")}</FieldLabel>
          <Input name="holdMinutes" inputMode="numeric" mono />
        </label>

        <Submit label={t("actions.raiseEscalation")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}
