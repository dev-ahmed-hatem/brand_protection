import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  currentPrincipal,
  listMfaDevices,
  listSessions,
  notifyPrefs,
  platformSettings,
} from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum, lri, relative } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  cn,
  DataRow,
  DateText,
  Note,
  Num,
  SectionHead,
  SettingRow,
  Tag,
  TD,
  TH,
  TableWrap,
} from "@/components/ui/primitives";
import { IconKey, IconLock, IconUser } from "@/components/chrome/icons";
import { mfaStep, TwoFactorSetting } from "@/components/domain/twoFactor";
import { recoveryCodesOnce, reissueCodesAction } from "@/lib/security";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  ChangePasswordPanel,
  Deployed,
  IdentityForm,
  PreferenceToggle,
  PreferencesForm,
  RevokeOthers,
  SessionDevice,
  SessionRevoke,
} from "@/components/domain/accountForms";
import { errorMessage } from "@/lib/formResult";
import { revokeOtherSessionsAction } from "@/lib/accountActions";

/* Your profile.
 *
 * Four groups, in the order a user actually comes here for: who you are,
 * how the interface behaves, how you sign in, and what you get told about.
 *
 * Two things are read-only on purpose and say so:
 *
 *   · Role. A user cannot change their own role — self-elevation is the
 *     first thing any permission model has to refuse, and a disabled
 *     control with a stated reason is clearer than a missing field.
 *   · The second factor cannot be turned off here. MFA is mandatory for
 *     operator accounts (NFR-SEC-04), so the control is drawn disabled with
 *     the rule that locks it named beside it — see `TwoFactorSetting`, which
 *     is the same component the portal uses, where the user often DOES have
 *     the choice.
 *
 * There is no personal long-lived API key here, and the API section says
 * why: keys are issued per tenant, not per person, so revoking a departing
 * analyst's access is one action in one place rather than a hunt. */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function ProfilePage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* `?mfa=` carries the two-factor step, and `?error=` the backend's own
     wording for a failed one. No client state: each step is linkable and
     survives a reload. */
  searchParams: Promise<{
    mfa?: string;
    mfaOff?: string;
    /** Which account panel is open — only `password` so far, since the
     *  identity and preference forms are always open and the two-factor
     *  steps have `?mfa=` of their own. */
    act?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const query = await searchParams;
  const { mfa: step, mfaOff, m, mAr } = query;
  const t = makeT(locale);

  const principal = await currentPrincipal();
  const user = principal.user;
  const sessions = await listSessions();
  const devices = await listMfaDevices();
  const prefs = await notifyPrefs();
  const { session, locale: localeDefaults } = await platformSettings();
  const unusedCodes = principal.recoveryCodesRemaining;
  const codes = await recoveryCodesOnce();

  const back = `/${locale}/console/profile`;
  const panel = query.act ?? "";
  /* One query convention, two readers. `?error=` is written by every action
     on this screen; `TwoFactorSetting` reads it for its own steps, and this
     is the same message for the rest. */
  const failed = errorMessage(locale, query, t("actions.failed"));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("profile.title")} caption={t("profile.subtitle")} />

      {/* ── Identity ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("profile.identity")} caption={t("profile.identityHint")} dense />
        <CardBody className="px-5 py-4">
          <IdentityForm
            user={user}
            locale={locale}
            t={t}
            back={back}
            error={panel === "identity" ? failed : undefined}
          >
            <div className="flex shrink-0 items-center gap-3">
              <span
                aria-hidden
                className="inline-flex size-14 items-center justify-center rounded-pill bg-accent-subtle font-mono text-head font-semibold text-accent-text"
              >
                {user.initials}
              </span>
              <div className="flex flex-col gap-1 sm:hidden">
                <span className="display text-subhead">
                  {locale === "ar" ? user.nameAr : user.name}
                </span>
                <Tag tone="accent">{t(`roles.${user.role}`)}</Tag>
              </div>
            </div>
          </IdentityForm>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Preferences ────────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("profile.preferences")} dense />
          <CardBody className="px-5 py-4">
            <PreferencesForm user={user} locale={locale} t={t} back={back}>
              {/* Not a field: the numeral system is deployment
                  configuration, read back from the running process. */}
              <SettingRow label={t("profile.numerals")} hint={t("profile.numeralsHint")}>
                <Deployed t={t}>{localeDefaults.numerals}</Deployed>
              </SettingRow>
            </PreferencesForm>
          </CardBody>
        </Card>

        {/* ── Password and factors ───────────────────────────────────── */}
        <Card>
          <CardHead title={t("profile.security")} dense />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border-subtle pb-4">
              <div className="flex min-w-0 items-center gap-2.5">
                <IconLock className="size-[18px] shrink-0 text-ink-3" />
                <span className="flex min-w-0 flex-col">
                  <span className="text-ui font-medium text-ink">{t("profile.password")}</span>
                  <span className="text-body text-ink-3">
                    {t("profile.passwordChanged")}{" "}
                    {principal.user.passwordChangedAt ? (
                      <DateText>
                        {fmtDate(principal.user.passwordChangedAt, locale)}
                      </DateText>
                    ) : (
                      t("profile.passwordChangedUnknown")
                    )}
                  </span>
                </span>
              </div>
              <ActionLink href={`${back}?act=password`}>
                {t("profile.changePassword")}
              </ActionLink>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 pt-1">
              <span className="flex min-w-0 flex-col">
                <span className="text-ui font-medium text-ink">{t("profile.recoveryCodes")}</span>
                <span className="text-body text-ink-3">
                  <Num>{t("profile.recoveryCodesLeft", { n: fmtNum(unusedCodes, locale) })}</Num>
                </span>
              </span>
              {/* Codes are spent one at a time, and an operator may not
                  disable the factor to get a new set (NFR-SEC-04), so
                  reissuing is the only route to more. Issuing retires the
                  unused old ones, which the hint beside it says. */}
              <ActionButton
                action={reissueCodesAction}
                fields={{}}
                locale={locale}
                back={back}
                label={t("profile.regenerateCodes")}
                disabled={!principal.mfa.enrolled}
                title={
                  principal.mfa.enrolled ? t("profile.regenerateHint") : t("profile.enrolFirst")
                }
              />
            </div>
          </CardBody>
        </Card>

        {/* ── Two-factor sign-in ─────────────────────────────────────────
            The same component the portal renders. An operator is compelled
            by NFR-SEC-04, so what they get here is the locked form of the
            control with the rule named — not a different screen. */}
        <TwoFactorSetting
          locale={locale}
          t={t}
          mfa={principal.mfa}
          devices={devices}
          step={mfaStep(step)}
          codes={codes}
          /* A failure, and one of this card's. Every action on this screen
             writes the same three `?error=` keys, so the `mfa` marker is
             what says whose refusal it is — without it, a rejected password
             change was also reported here, beside a control that had
             nothing to do with it. Both halves are needed: `?mfa=codes` is
             a success and carries no error at all. */
          error={
            query.error && query.mfa !== undefined
              ? (locale === "ar" ? mAr || m : m) || t("auth.signInFailed")
              : undefined
          }
          justDisabled={mfaOff !== undefined}
          returnTo={`/${locale}/console/profile`}
        />
      </div>

      {panel === "password" ? (
        <ChangePasswordPanel
          locale={locale}
          t={t}
          back={back}
          closeHref={back}
          error={failed}
        />
      ) : null}

      {/* ── Sessions ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("profile.sessions")}
          caption={t("profile.sessionsHint")}
          dense
          trailing={<RevokeOthers locale={locale} t={t} back={back} />}
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="760px">
            <thead>
              <tr>
                <TH>{t("profile.device")}</TH>
                <TH width="160px" className="hidden md:table-cell">
                  {t("audit.sourceIp")}
                </TH>
                <TH width="150px" className="hidden lg:table-cell">
                  {t("profile.started")}
                </TH>
                <TH width="130px">{t("profile.lastActive")}</TH>
                <TH width="110px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.id}>
                  <TD>
                    <SessionDevice session={s} locale={locale} t={t} />
                  </TD>
                  <TD className="hidden md:table-cell">
                    <span className="ident text-meta text-ink-2">{s.ip}</span>
                  </TD>
                  <TD className="hidden lg:table-cell">
                    <DateText className="text-meta text-ink-2">
                      {fmtDateTime(s.startedAt, locale)}
                    </DateText>
                  </TD>
                  <TD>
                    <span className="text-body text-ink-2">{relative(s.lastSeenAt, t)}</span>
                  </TD>
                  <TD align="end">
                    {/* The current session is never offered for revocation —
                        signing yourself out from a row that looks like six
                        others is a trap, and "sign out" lives in the account
                        menu where it is expected. */}
                    <SessionRevoke session={s} locale={locale} t={t} back={back} />
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="border-t border-border-subtle px-5 py-3">
          <dl className="flex flex-wrap gap-x-8 gap-y-2">
            <div className="flex items-baseline gap-2">
              <dt className="label">{t("settings.absoluteLifetime")}</dt>
              <dd className="text-body font-medium text-ink-2">
                <Num>{fmtNum(session.absoluteHours, locale)}h</Num>
              </dd>
            </div>
            <div className="flex items-baseline gap-2">
              <dt className="label">{t("settings.idleTimeout")}</dt>
              <dd className="text-body font-medium text-ink-2">
                <Num>{fmtNum(session.idleMinutes, locale)} min</Num>
              </dd>
            </div>
            <div className="flex items-baseline gap-2">
              <dt className="label">{t("settings.invalidateOnRoleChange")}</dt>
              <dd className="text-body font-medium text-ink-2">
                {session.invalidateOnRoleChange ? t("common.yes") : t("common.no")}
              </dd>
            </div>
          </dl>
        </CardBody>
      </Card>

      {/* ── Notification matrix (FR-COM-10) ─────────────────────────── */}
      <Card>
        <CardHead title={t("profile.notifications")} caption={t("profile.notificationsHint")} dense />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="620px">
            <thead>
              <tr>
                <TH>{t("common.filter")}</TH>
                <TH width="108px" align="center">
                  {t("profile.inApp")}
                </TH>
                <TH width="108px" align="center">
                  {t("profile.email")}
                </TH>
                <TH width="120px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {prefs.map((p) => (
                <tr key={p.id}>
                  <TD>
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="text-ui text-ink">
                        {locale === "ar" ? p.labelAr : p.label}
                      </span>
                      <span className="text-meta leading-snug text-ink-3">
                        {locale === "ar" ? p.detailAr : p.detail}
                      </span>
                    </span>
                  </TD>
                  <TD align="center">
                    <span className="inline-flex justify-center">
                      <PreferenceToggle
                        pref={p}
                        channel="inApp"
                        locale={locale}
                        t={t}
                        back={back}
                      />
                    </span>
                  </TD>
                  <TD align="center">
                    <span className="inline-flex justify-center">
                      <PreferenceToggle
                        pref={p}
                        channel="email"
                        locale={locale}
                        t={t}
                        back={back}
                      />
                    </span>
                  </TD>
                  <TD align="end">
                    {p.locked ? (
                      <span
                        className="inline-flex items-center gap-1.5 whitespace-nowrap text-meta font-medium text-med-ink"
                        title={lri(t("profile.lockedPrefHint"))}
                      >
                        <IconLock className="size-3.5 shrink-0" />
                        {t("profile.lockedPref")}
                      </span>
                    ) : null}
                  </TD>
                </tr>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="border-t border-border-subtle px-5 py-3">
          <Note tone="warn">{t("profile.lockedPrefHint")}</Note>
        </CardBody>
      </Card>

      {/* ── API access and account ──────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("profile.apiAccess")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-ui leading-relaxed text-ink-2">{t("profile.apiAccessHint")}</p>
            <Link
              href={`/${locale}/console/integrations/api-keys`}
              className="t-fast inline-flex items-center gap-1.5 self-start text-ui font-medium text-accent-text hover:underline"
            >
              <IconKey className="size-4" />
              {t("integrations.keysTitle")}
            </Link>
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("profile.dangerZone")} dense />
          <CardBody className="px-5 py-1">
            <dl className="flex flex-col">
              <DataRow label={t("common.created")}>
                <DateText>{fmtDate(user.createdAt, locale)}</DateText>
              </DataRow>
              <DataRow label={t("users.lastSignIn")}>
                <DateText>
                  {user.lastSignInAt ? fmtDateTime(user.lastSignInAt, locale) : t("common.never")}
                </DateText>
              </DataRow>
              <DataRow label={t("common.scope")}>
                <span className="flex items-center gap-1.5">
                  <IconUser className="size-4 text-ink-3" />
                  {t("app.operator")}
                </span>
              </DataRow>
            </dl>
            <div className={cn("flex flex-wrap gap-2 border-t border-border-subtle pt-3")}>
              {/* "Everywhere else", not "everywhere": the endpoint spares
                  the caller's own session, because a control that signs you
                  out of the page you pressed it on cannot report what it
                  did. */}
              <ActionButton
                action={revokeOtherSessionsAction}
                fields={{}}
                locale={locale}
                back={back}
                label={t("profile.signOutAll")}
                variant="danger"
                title={t("profile.signOutAllHint")}
              />
            </div>
          </CardBody>
        </Card>
      </div>

      {/* A refusal that belongs to no open panel — a revoked session that
          was already gone, a locked notification — lands here. */}
      {failed && !panel ? <Note tone="bad">{failed}</Note> : null}
    </div>
  );
}
