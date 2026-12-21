import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import {
  currentPortalUser,
  listMfaDevices,
  listSessions,
  portalPolicy,
} from "@/lib/data";
import { currentPrincipal } from "@/lib/data";
import { fmtDate, fmtDateTime, fmtNum, relative } from "@/lib/format";
import {
  Card,
  CardBody,
  CardHead,
  DataRow,
  DateText,
  Note,
  Num,
  SectionHead,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { IconLock } from "@/components/chrome/icons";
import {
  mfaStep,
  TenantMfaPolicy,
  TwoFactorSetting,
} from "@/components/domain/twoFactor";
import { recoveryCodesOnce } from "@/lib/security";
import { ActionLink } from "@/components/domain/formShell";
import {
  ChangePasswordPanel,
  IdentityForm,
  PreferencesForm,
  RevokeOthers,
  SessionDevice,
  SessionRevoke,
} from "@/components/domain/accountForms";
import { errorMessage } from "@/lib/formResult";

/* The tenant user's own profile.
 *
 * Deliberately shorter than the operator's. A client_admin has a name, a
 * language, a password and a set of sessions; they have no role to inspect,
 * no API keys and no cross-tenant anything. Showing them an operator-shaped
 * settings page would imply capabilities they do not have.
 *
 * The one place this page pushes harder than the console's is MFA, and it is
 * the one place a tenant user has a choice the operator does not. We cannot
 * lock a client out of their own evidence by our own policy, so this
 * deployment does not compel a second factor of them — which for a long time
 * meant they had no way to turn one ON either. They do now, and a
 * client_admin can raise the floor for their own colleagues without us
 * editing settings for one account.
 *
 * So two cards, not one: `TwoFactorSetting` is the user's own factor (the
 * same component the console renders, in the form where the choice is
 * theirs), and `TenantMfaPolicy` is the organisation's floor, shown only to
 * a client_admin.
 */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PortalProfilePage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* `?mfa=` carries the two-factor step and `?error=` the backend's own
     wording for a failed one. No client state: each step is linkable and
     survives a reload. */
  searchParams: Promise<{
    mfa?: string;
    mfaOff?: string;
    /** Which account panel is open. Only `password` here — the identity and
     *  preference forms are always open, and the two-factor steps have
     *  `?mfa=` of their own. */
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
  const user = await currentPortalUser();
  const tenant = principal.tenant;
  /* The portal exists only inside a tenant. An operator who reaches this URL
     has no tenant of their own, so there is no profile to render — the console
     is where their own account lives. */
  if (!tenant) notFound();
  const sessions = await listSessions();
  const devices = await listMfaDevices();
  const codes = await recoveryCodesOnce();
  const { session } = await portalPolicy();

  /* Same authority as inviting and suspending colleagues. Rendering only —
     the endpoint checks `users.manage` for itself (FR-RBAC-02). */
  const mayShapePolicy = principal.capabilities.includes("users.manage");

  const back = `/${locale}/portal/profile`;
  const panel = query.act ?? "";
  const failed = errorMessage(locale, query, t("actions.failed"));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("portal.profileTitle")} caption={t("portal.profileSubtitle")} />

      {/* ── Identity ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("profile.identity")} dense />
        <CardBody className="px-5 py-5">
          <IdentityForm
            user={user}
            locale={locale}
            t={t}
            back={back}
            error={panel === "identity" ? failed : undefined}
          >
            <span
              aria-hidden
              className="inline-flex size-14 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-head font-semibold text-accent-text"
            >
              {user.initials}
            </span>
          </IdentityForm>

          {/* Which organisation this account belongs to, below the form
              rather than in it. It is not a field: a portal user has exactly
              one tenant and no way to change it, and a locked select among
              editable ones reads as something that might become editable. */}
          <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-border pt-3.5">
            <span className="label">{t("cases.tenant")}</span>
            <span className="flex min-w-0 items-center gap-2">
              <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
              <span className="min-w-0 truncate text-ui text-ink-2">
                {locale === "ar" ? tenant.nameAr : tenant.name}
              </span>
            </span>
          </div>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Preferences ────────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("profile.preferences")} dense />
          <CardBody className="px-5 py-4">
            <PreferencesForm user={user} locale={locale} t={t} back={back} />
          </CardBody>
        </Card>

        {/* ── Security ───────────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("profile.security")} dense />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <span className="flex min-w-0 items-center gap-2.5">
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
              </span>
              <ActionLink href={`${back}?act=password`}>
                {t("profile.changePassword")}
              </ActionLink>
            </div>
          </CardBody>
        </Card>

        {/* ── Two-factor sign-in ─────────────────────────────────────────
            The same component the console renders. Here it usually arrives
            in the form where the choice is the user's own — which is the
            state the console never sees. */}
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
          /* The argument, where nothing is compelling them and they have not
             chosen it. Stated in terms of what is at stake — the reports and
             evidence reachable from this account. The console passes none:
             an operator has no choice to be argued into. */
          recommendation={t("portal.mfaRecommended")}
          returnTo={`/${locale}/portal/profile`}
        />

        {/* ── The organisation's floor ───────────────────────────────── */}
        {mayShapePolicy ? (
          <TenantMfaPolicy
            locale={locale}
            t={t}
            tenantId={tenant.id}
            required={tenant.mfaRequired}
            returnTo={`/${locale}/portal/profile`}
          />
        ) : null}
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
          <TableWrap minWidth="720px">
            <thead>
              <tr>
                <TH>{t("profile.device")}</TH>
                <TH width="160px" className="hidden md:table-cell">
                  {t("audit.sourceIp")}
                </TH>
                <TH width="160px" className="hidden lg:table-cell">
                  {t("profile.started")}
                </TH>
                <TH width="140px">{t("profile.lastActive")}</TH>
                <TH width="118px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <TR key={s.id}>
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
                    <SessionRevoke session={s} locale={locale} t={t} back={back} />
                  </TD>
                </TR>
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
          </dl>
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
          </dl>
        </CardBody>
      </Card>

      {failed && !panel ? <Note tone="bad">{failed}</Note> : null}
    </div>
  );
}
