import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import type { MfaDevice } from "@/lib/types";
import type { MfaState } from "@/lib/data";
import {
  acknowledgeCodesAction,
  beginSelfEnrolment,
  confirmSelfEnrolmentAction,
  disableMfaAction,
  setTenantMfaPolicyAction,
} from "@/lib/security";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  FieldLabel,
  Input,
  LinkButton,
  Note,
  StatusPill,
  Tag,
} from "@/components/ui/primitives";
import { OtpField } from "@/components/chrome/authShell";
import { IconKey, IconLock, IconShieldCheck } from "@/components/chrome/icons";

/* ─────────────────────────────────────────────────────────────────────────
 * Two-factor sign-in, as a setting.
 *
 * One component for both scopes. The operator console and the client portal
 * ask the same question of the same endpoint and differ only in the answer
 * they get back, so forking this into two screens would be forking the one
 * thing that must not drift: who is allowed to turn the control off.
 *
 * ── Why the row has four states, not two ─────────────────────────────────
 * A second factor is a floor somebody may have set, plus a choice the user
 * may still have. Those are different facts, and a single on/off switch can
 * only show one of them:
 *
 *   on,  locked    — policy compels it. The caption names WHICH rule, so a
 *                    greyed-out control is explained rather than mysterious.
 *   on,  the user's own — they added it and may remove it.
 *   off, the user's own — nothing compels them; the control is an argument.
 *   off, compelled  — unreachable here. An account that is compelled and
 *                    bare cannot get past sign-in without enrolling, so this
 *                    screen never sees it.
 *
 * `mfa.enforcedBy` and `mfa.canDisable` both come from the server, computed
 * from the same function the endpoint enforces with. Nothing here decides
 * anything (FR-RBAC-02) — the control is drawn from the answer, and the
 * endpoint refuses regardless of what was drawn.
 *
 * ── Why the steps live in the URL ────────────────────────────────────────
 * `?mfa=enrol`, `?mfa=codes` and `?mfa=off` stand in for client state, the
 * same pattern the tables and the password-reset screen use. Each step is
 * linkable, survives a reload and works with scripting off — which matters
 * more here than elsewhere, because a user locked out of their own security
 * settings by a failed script has no second route in.
 * ───────────────────────────────────────────────────────────────────────── */

export type MfaStep = "enrol" | "codes" | "off" | null;

/** Read `?mfa=` without letting an arbitrary value through. */
export function mfaStep(value: string | undefined): MfaStep {
  return value === "enrol" || value === "codes" || value === "off" ? value : null;
}

export async function TwoFactorSetting({
  locale,
  t,
  mfa,
  devices,
  step,
  codes,
  error,
  justDisabled,
  recommendation,
  returnTo,
}: {
  locale: Locale;
  t: T;
  mfa: MfaState;
  devices: MfaDevice[];
  step: MfaStep;
  /** Shown once, straight after enrolling. The server keeps keyed hashes and
   *  cannot produce them again. */
  codes: string[];
  /** The backend's own wording, in the reader's language. */
  error?: string;
  justDisabled?: boolean;
  /** The argument for turning it on, where nothing compels it. Belongs
   *  beside the control rather than in a note somewhere else on the page:
   *  the portal states it in terms of what is at stake for this account,
   *  and the console has no argument to make because the answer is already
   *  settled for an operator. */
  recommendation?: string;
  returnTo: string;
}) {
  const hidden = (
    <>
      <input type="hidden" name="locale" value={locale} />
      <input type="hidden" name="return" value={returnTo} />
    </>
  );

  /* Switched off for this phase. The endpoint refuses enrolment outright
     (FR-RBAC-02), so offering a control here would be offering a refusal.
     A sentence saying the deployment does not use one is the honest row —
     and it does not say "disabled", which would read as this account
     having turned something off.

     Devices already enrolled are left alone and are not listed: they are
     not in force, and showing them would invite somebody to manage a
     factor that is not protecting anything. They come back when the
     switch does. */
  if (!mfa.available) {
    return (
      <Card>
        <CardHead
          title={t("security.twoFactor")}
          dense
          trailing={<StatusPill tone="idle" label={t("security.notInUse")} />}
        />
        <CardBody className="flex items-start gap-2.5 px-5 py-4">
          <IconShieldCheck className="mt-0.5 size-[18px] shrink-0 text-ink-3" />
          <span className="flex min-w-0 flex-col gap-0.5">
            <span className="text-ui font-medium text-ink">
              {t("security.authenticatorApp")}
            </span>
            <span className="text-body leading-relaxed text-ink-3">
              {t("security.notInUseHint")}
            </span>
          </span>
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardHead
        title={t("security.twoFactor")}
        dense
        trailing={
          <StatusPill
            tone={mfa.enrolled ? "ok" : "idle"}
            label={mfa.enrolled ? t("common.enabled") : t("common.disabled")}
          />
        }
      />
      <CardBody className="flex flex-col gap-4 px-5 py-4">
        {error ? <Note tone="bad">{error}</Note> : null}
        {justDisabled ? <Note tone="good">{t("security.disabledDone")}</Note> : null}

        {/* The row itself: what is true now, and who decided it. */}
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
          <span className="flex min-w-0 items-start gap-2.5">
            <IconShieldCheck className="mt-0.5 size-[18px] shrink-0 text-ink-3" />
            <span className="flex min-w-0 flex-col gap-0.5">
              <span className="text-ui font-medium text-ink">
                {t("security.authenticatorApp")}
              </span>
              <span className="text-body leading-relaxed text-ink-3">
                {mfa.enforcedBy
                  ? t(`security.enforcedBy.${mfa.enforcedBy}`)
                  : mfa.enrolled
                    ? t("security.yourChoice")
                    : t("security.notSetUp")}
              </span>
            </span>
          </span>

          {step === null ? (
            <TwoFactorControl t={t} mfa={mfa} returnTo={returnTo} />
          ) : null}
        </div>

        {/* Devices, once there is more than the fact that one exists. */}
        {mfa.enrolled && step === null && devices.length > 0 ? (
          <ul className="flex flex-col border-t border-border-subtle pt-1">
            {devices.map((d) => (
              <li
                key={d.id}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border-subtle py-2.5 last:border-0"
              >
                <IconKey className="size-[17px] shrink-0 text-ink-3" />
                <span className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
                  <span className="truncate text-ui text-ink">{d.label}</span>
                  {d.primary ? <Tag tone="ok">{t("profile.mfaPrimary")}</Tag> : null}
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {recommendation && !mfa.enrolled && !mfa.required && step === null ? (
          <Note tone="warn">{recommendation}</Note>
        ) : null}

        {step === "enrol" ? (
          <EnrolStep t={t} hidden={hidden} returnTo={returnTo} />
        ) : null}
        {step === "codes" ? <CodesStep t={t} codes={codes} hidden={hidden} /> : null}
        {step === "off" ? <DisableStep t={t} hidden={hidden} returnTo={returnTo} /> : null}
      </CardBody>
    </Card>
  );
}

/** The one control, in whichever of its three forms applies. */
function TwoFactorControl({
  t,
  mfa,
  returnTo,
}: {
  t: T;
  mfa: MfaState;
  returnTo: string;
}) {
  if (!mfa.enrolled) {
    return (
      <LinkButton href={`${returnTo}?mfa=enrol`} variant="primary" size="md">
        <IconLock className="size-4" />
        {t("security.turnOn")}
      </LinkButton>
    );
  }

  if (mfa.canDisable) {
    return (
      <LinkButton href={`${returnTo}?mfa=off`} size="md">
        {t("security.turnOff")}
      </LinkButton>
    );
  }

  /* Compelled. Disabled rather than absent, and the caption beside it has
     already said which rule is doing it — a control that silently vanishes
     teaches the reader nothing about the policy they are under. */
  return (
    <Button disabled size="md" title={t(`security.enforcedBy.${mfa.enforcedBy ?? "role"}`)}>
      {t("security.turnOff")}
    </Button>
  );
}

/* ── Step: turning it on ─────────────────────────────────────────────────
 * The same two paths the sign-in enrolment screen offers, and for the same
 * reason: there is no QR code, because encoding one needs either a
 * dependency this project does not carry or a hand-written encoder nobody
 * here can verify, and a QR that does not scan is worse than none. The
 * `otpauth://` link opens the authenticator on the device holding the
 * screen; the setup key is the path on a desktop. */
async function EnrolStep({
  t,
  hidden,
  returnTo,
}: {
  t: T;
  hidden: ReactNode;
  returnTo: string;
}) {
  const enrolment = await beginSelfEnrolment();

  if (!enrolment) {
    return <Note tone="bad">{t("auth.enrolStartFailed")}</Note>;
  }

  return (
    <form
      action={confirmSelfEnrolmentAction}
      className="flex flex-col gap-4 border-t border-border-subtle pt-4"
    >
      {hidden}
      <input type="hidden" name="deviceId" value={enrolment.deviceId} />

      <div className="flex min-w-0 flex-col gap-2">
        <FieldLabel hint={t("auth.enrollStepAppHint")}>{t("auth.enrollSecret")}</FieldLabel>
        <code
          className="ident block break-all rounded-xs border border-border bg-sunken px-2.5 py-2 text-ui leading-relaxed text-ink"
          /* The key is an identifier, not prose: LTR even on the Arabic
             side, where a bidi reorder would make it unreadable. */
          dir="ltr"
        >
          {grouped(enrolment.secret)}
        </code>
        <a
          href={enrolment.uri}
          className="self-start text-ui font-medium text-accent-text hover:underline"
          dir="ltr"
        >
          {t("auth.enrollStepApp")} →
        </a>
      </div>

      {/* No autofocus. On the sign-in screen the code box is the only thing
          on the page; here it is halfway down a settings page, and pulling
          focus would scroll the reader past the setup key they have not
          used yet. */}
      <OtpField
        label={t("auth.mfaCode")}
        hint={t("login.mfaHint")}
        id="settings-otp"
        autoFocus={false}
      />

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="primary" size="md">
          {t("security.turnOn")}
        </Button>
        <LinkButton href={returnTo} variant="quiet" size="md">
          {t("common.cancel")}
        </LinkButton>
      </div>
    </form>
  );
}

/* ── Step: the recovery codes ────────────────────────────────────────────
 * Shown exactly once. They exist in plaintext only in the response that
 * minted them, so a user who navigates away loses them — which the note says
 * outright rather than implying they can come back for them. */
function CodesStep({
  t,
  codes,
  hidden,
}: {
  t: T;
  codes: string[];
  hidden: ReactNode;
}) {
  if (codes.length === 0) {
    return <Note tone="neutral">{t("auth.recoveryGone")}</Note>;
  }

  return (
    <div className="flex flex-col gap-3 border-t border-border-subtle pt-4">
      <Note tone="good">{t("security.enabledDone")}</Note>

      <p className="label">{t("auth.recoveryTitle")}</p>
      <ul
        className="grid grid-cols-2 gap-x-4 gap-y-1.5 rounded-sm border border-border bg-sunken px-3 py-3 sm:grid-cols-4"
        dir="ltr"
      >
        {codes.map((code) => (
          <li key={code} className="ident text-body text-ink-2">
            {code}
          </li>
        ))}
      </ul>

      <Note tone="warn">{t("auth.enrollCodesHint")}</Note>

      <form action={acknowledgeCodesAction}>
        {hidden}
        <Button type="submit" variant="primary" size="md">
          {t("auth.recoverySaved")}
        </Button>
      </form>
    </div>
  );
}

/* ── Step: turning it off ────────────────────────────────────────────────
 * The password field is the point of this step existing at all. Every other
 * setting on the page can be put back; this one permanently lowers the
 * account's own defences, and it is the first thing somebody at an unlocked
 * laptop would reach for. The consequences are stated before the button, not
 * discovered after it. */
function DisableStep({
  t,
  hidden,
  returnTo,
}: {
  t: T;
  hidden: ReactNode;
  returnTo: string;
}) {
  return (
    <form
      action={disableMfaAction}
      className="flex flex-col gap-4 border-t border-border-subtle pt-4"
    >
      {hidden}

      <Note tone="warn">{t("security.disableWarning")}</Note>

      <label className="flex max-w-[320px] flex-col gap-1.5">
        <FieldLabel hint={t("security.confirmPasswordHint")}>
          {t("profile.password")}
        </FieldLabel>
        <Input
          name="password"
          type="password"
          autoComplete="current-password"
          required
          className="h-10"
        />
      </label>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="danger" size="md">
          {t("security.turnOff")}
        </Button>
        <LinkButton href={returnTo} variant="quiet" size="md">
          {t("common.cancel")}
        </LinkButton>
      </div>
    </form>
  );
}

/** Grouped in fours. A 32-character base32 secret typed by hand from an
 *  unbroken run is where transcription errors come from. */
function grouped(secret: string): string {
  return (secret.match(/.{1,4}/g) ?? []).join(" ");
}

/* ─────────────────────────────────────────────────────────────────────────
 * The client's own floor.
 *
 * Only a client_admin sees this, and only for their own tenant. It is the
 * same authority as inviting and suspending colleagues, applied to the same
 * people.
 *
 * The caption is the load-bearing part. "Required" and "everyone has it on"
 * are a dangerous pair to confuse: lowering this floor disables nobody's
 * second factor, it returns the choice to each of them — so the screen says
 * that rather than leaving it to be found out after the fact.
 * ───────────────────────────────────────────────────────────────────────── */

export function TenantMfaPolicy({
  locale,
  t,
  tenantId,
  required,
  returnTo,
}: {
  locale: Locale;
  t: T;
  tenantId: string;
  required: boolean;
  returnTo: string;
}) {
  return (
    <Card>
      <CardHead
        title={t("security.orgPolicy")}
        caption={t("security.orgPolicyHint")}
        dense
        trailing={
          <StatusPill
            tone={required ? "ok" : "idle"}
            label={required ? t("security.orgRequired") : t("security.orgOptional")}
          />
        }
      />
      <CardBody className="flex flex-col gap-3 px-5 py-4">
        <p className="text-body leading-relaxed text-ink-2">
          {required ? t("security.orgOnExplain") : t("security.orgOffExplain")}
        </p>

        <form action={setTenantMfaPolicyAction} className="self-start">
          <input type="hidden" name="locale" value={locale} />
          <input type="hidden" name="return" value={returnTo} />
          <input type="hidden" name="tenantId" value={tenantId} />
          <input type="hidden" name="required" value={required ? "0" : "1"} />
          <Button type="submit" variant={required ? "default" : "primary"} size="md">
            {required ? t("security.orgStopRequiring") : t("security.orgStartRequiring")}
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}
