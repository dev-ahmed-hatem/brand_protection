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
  Button,
  Card,
  CardBody,
  CardHead,
  DataRow,
  DateText,
  FieldLabel,
  Input,
  Note,
  Num,
  SectionHead,
  Select,
  SettingRow,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { IconDevice, IconLock } from "@/components/chrome/icons";
import {
  mfaStep,
  TenantMfaPolicy,
  TwoFactorSetting,
} from "@/components/domain/twoFactor";
import { recoveryCodesOnce } from "@/lib/security";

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
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const { mfa: step, mfaOff, error, m, mAr } = await searchParams;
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

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("portal.profileTitle")} caption={t("portal.profileSubtitle")} />

      {/* ── Identity ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("profile.identity")} dense />
        <CardBody className="flex flex-col gap-5 px-5 py-5 sm:flex-row sm:items-start">
          <span
            aria-hidden
            className="inline-flex size-14 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-head font-semibold text-accent-text"
          >
            {user.initials}
          </span>

          <div className="grid min-w-0 flex-1 grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("profile.displayName")}</FieldLabel>
              <Input value={locale === "ar" ? user.nameAr : user.name} />
            </label>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("login.email")}</FieldLabel>
              <Input value={user.email} mono />
            </label>
            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("users.role")}</FieldLabel>
              <div className="flex h-8 items-center gap-2 rounded-sm border border-border-subtle bg-sunken px-2.5">
                <IconLock className="size-3.5 shrink-0 text-muted" />
                <span className="min-w-0 truncate text-ui text-ink-2">
                  {t(`roles.${user.role}`)}
                </span>
              </div>
            </div>
            <div className="flex flex-col gap-1.5">
              <FieldLabel>{t("cases.tenant")}</FieldLabel>
              <div className="flex h-8 items-center gap-2 rounded-sm border border-border-subtle bg-sunken px-2.5">
                <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                <span className="min-w-0 truncate text-ui text-ink-2">
                  {locale === "ar" ? tenant.nameAr : tenant.name}
                </span>
              </div>
            </div>
          </div>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Preferences ────────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("profile.preferences")} dense />
          <CardBody className="px-5 py-1">
            <SettingRow
              label={t("profile.interfaceLanguage")}
              hint={t("profile.interfaceLanguageHint")}
            >
              <Select
                value={locale}
                className="w-[140px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("profile.timezone")} hint={t("profile.timezoneHint")}>
              <Select
                value={user.timezone}
                className="w-[180px]"
                options={[
                  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
                  { value: "UTC", label: "UTC" },
                ]}
              />
            </SettingRow>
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
                    <DateText>{fmtDate("2026-10-02T00:00:00Z", locale)}</DateText>
                  </span>
                </span>
              </span>
              <Button size="sm">{t("profile.changePassword")}</Button>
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
          error={error ? (locale === "ar" ? mAr || m : m) || t("auth.signInFailed") : undefined}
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

      {/* ── Sessions ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("profile.sessions")}
          caption={t("profile.sessionsHint")}
          dense
          trailing={
            <Button size="sm" variant="danger">
              {t("profile.signOutOthers")}
            </Button>
          }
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
                <TH width="118px" align="end" />
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <TR key={s.id}>
                  <TD>
                    <span className="flex items-center gap-2.5">
                      <IconDevice className="size-[17px] shrink-0 text-ink-3" />
                      <span className="flex min-w-0 flex-col">
                        <span className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate text-ui text-ink">{s.device}</span>
                          {s.current ? <Tag tone="accent">{t("profile.thisSession")}</Tag> : null}
                        </span>
                        <span className="truncate text-meta text-ink-3">
                          {s.browser} · {locale === "ar" ? s.locationAr : s.location}
                        </span>
                      </span>
                    </span>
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
                    {s.current ? (
                      <span className="text-meta text-muted">—</span>
                    ) : (
                      <Button size="sm" variant="quiet">
                        {t("profile.signOutSession")}
                      </Button>
                    )}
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

      <Note tone="neutral">{t("common.unsavedHint")}</Note>
    </div>
  );
}
