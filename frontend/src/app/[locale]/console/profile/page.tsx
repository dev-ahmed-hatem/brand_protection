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
  Button,
  Card,
  CardBody,
  CardHead,
  cn,
  DataRow,
  DateText,
  FieldLabel,
  Input,
  Note,
  Num,
  SectionHead,
  Select,
  SettingRow,
  StatusPill,
  Tag,
  TD,
  TH,
  TableWrap,
  Toggle,
} from "@/components/ui/primitives";
import { IconDevice, IconKey, IconLock, IconUser } from "@/components/chrome/icons";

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
 *   · The second factor cannot be removed, only replaced. MFA is mandatory
 *     for operator accounts, so "delete" is not an operation that exists.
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
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  const principal = await currentPrincipal();
  const user = principal.user;
  const sessions = await listSessions();
  const devices = await listMfaDevices();
  const prefs = await notifyPrefs();
  const { session, locale: localeDefaults } = await platformSettings();
  const unusedCodes = principal.recoveryCodesRemaining;

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("profile.title")} caption={t("profile.subtitle")} />

      {/* ── Identity ─────────────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("profile.identity")} caption={t("profile.identityHint")} dense />
        <CardBody className="flex flex-col gap-5 px-5 py-4 sm:flex-row sm:items-start">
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
              {/* Not a Select. A user changing their own role is the first
                  thing a permission model has to refuse, so the field shows
                  the value and the lock rather than offering the control and
                  rejecting it server-side. */}
              <div className="flex h-8 items-center gap-2 rounded-sm border border-border-subtle bg-sunken px-2.5">
                <IconLock className="size-3.5 shrink-0 text-muted" />
                <span className="min-w-0 truncate text-ui text-ink-2">
                  {t(`roles.${user.role}`)}
                </span>
              </div>
            </div>
            <label className="flex flex-col gap-1.5">
              <FieldLabel>{t("profile.jobTitle")}</FieldLabel>
              <Input value={locale === "ar" ? "محلّلة أمن أولى" : "Senior security analyst"} />
            </label>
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
                className="w-[128px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("profile.timezone")} hint={t("profile.timezoneHint")}>
              <Select
                value={user.timezone}
                className="w-[168px]"
                options={[
                  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
                  { value: "Asia/Dubai", label: "Asia/Dubai (UTC+4)" },
                  { value: "UTC", label: "UTC" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("profile.numerals")} hint={t("profile.numeralsHint")}>
              <Tag mono>{localeDefaults.numerals}</Tag>
            </SettingRow>
          </CardBody>
        </Card>

        {/* ── Password and factors ───────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("profile.security")}
            trailing={<StatusPill tone="ok" label={t("common.enabled")} />}
            dense
          />
          <CardBody className="flex flex-col gap-4 px-5 py-4">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border-subtle pb-4">
              <div className="flex min-w-0 items-center gap-2.5">
                <IconLock className="size-[18px] shrink-0 text-ink-3" />
                <span className="flex min-w-0 flex-col">
                  <span className="text-ui font-medium text-ink">{t("profile.password")}</span>
                  <span className="text-body text-ink-3">
                    {t("profile.passwordChanged")}{" "}
                    <DateText>{fmtDate("2026-09-14T00:00:00Z", locale)}</DateText>
                  </span>
                </span>
              </div>
              <Button size="sm">{t("profile.changePassword")}</Button>
            </div>

            <div className="flex flex-col gap-2.5">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5">
                <span className="label">{t("profile.mfaDevices")}</span>
                <Button size="sm" variant="subtle">
                  {t("profile.addMfa")}
                </Button>
              </div>
              <ul className="flex flex-col">
                {devices.map((d) => (
                  <li
                    key={d.id}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border-subtle py-2.5 last:border-0"
                  >
                    {d.method === "webauthn" ? (
                      <IconKey className="size-[17px] shrink-0 text-ink-3" />
                    ) : (
                      <IconLock className="size-[17px] shrink-0 text-ink-3" />
                    )}
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                        <span className="truncate text-ui text-ink">{d.label}</span>
                        {d.primary ? <Tag tone="ok">{t("profile.mfaPrimary")}</Tag> : null}
                      </span>
                      <span className="text-meta text-ink-3">
                        {t(`users.mfaMethods.${d.method}`)} · {t("common.lastUsed")}{" "}
                        {d.lastUsedAt ? relative(d.lastUsedAt, t) : t("common.never")}
                      </span>
                    </span>
                    {/* Replace, never remove. */}
                    <Button size="sm" variant="quiet">
                      {t("common.edit")}
                    </Button>
                  </li>
                ))}
              </ul>
              <Note tone="accent">{t("profile.mfaMandatory")}</Note>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border-subtle pt-4">
              <span className="flex min-w-0 flex-col">
                <span className="text-ui font-medium text-ink">{t("profile.recoveryCodes")}</span>
                <span className="text-body text-ink-3">
                  <Num>{t("profile.recoveryCodesLeft", { n: fmtNum(unusedCodes, locale) })}</Num>
                </span>
              </span>
              <Button size="sm">{t("profile.regenerateCodes")}</Button>
            </div>
          </CardBody>
        </Card>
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
                <TH width="110px" align="end" />
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr key={s.id}>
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
                    {/* The current session is never offered for revocation —
                        signing yourself out from a row that looks like six
                        others is a trap, and "sign out" lives in the account
                        menu where it is expected. */}
                    {s.current ? (
                      <span className="text-meta text-muted">—</span>
                    ) : (
                      <Button size="sm" variant="quiet">
                        {t("profile.signOutSession")}
                      </Button>
                    )}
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
                <TH width="120px" align="end" />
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
                      <Toggle on={p.inApp} label={`${p.label} — ${t("profile.inApp")}`} />
                    </span>
                  </TD>
                  <TD align="center">
                    <span className="inline-flex justify-center">
                      <Toggle on={p.email} label={`${p.label} — ${t("profile.email")}`} />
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
              <Button size="sm" variant="danger">
                {t("profile.signOutAll")}
              </Button>
            </div>
          </CardBody>
        </Card>
      </div>

      <Note tone="neutral">{t("common.unsavedHint")}</Note>
    </div>
  );
}
