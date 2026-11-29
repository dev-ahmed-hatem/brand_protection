import type { Locale, T } from "@/i18n";
import type { NotificationPreference, PlatformUser, UserSession } from "@/lib/types";
import {
  Button,
  FieldLabel,
  Input,
  Note,
  Select,
  Tag,
  Toggle,
} from "@/components/ui/primitives";
import { IconDevice, IconLock } from "@/components/chrome/icons";
import { ActionButton, Context, Panel, Submit } from "@/components/domain/formShell";
import {
  changePasswordAction,
  revokeOtherSessionsAction,
  revokeSessionAction,
  setNotificationPreferenceAction,
  updateProfileAction,
} from "@/lib/accountActions";

/* ─────────────────────────────────────────────────────────────────────────
 * The forms on an account screen.
 *
 * Shared between the operator console and the client portal, because the
 * two screens are the same screen: a user editing their own name, password,
 * sessions and notifications. They differ in what surrounds them — an
 * operator has no tenant settings, a client has no platform ones — and not
 * in this.
 *
 * Three of these are shaped by one decision each:
 *
 *   · Identity is an always-open form with a Save, not a panel. It is the
 *     first card on the screen and the thing people came for; making them
 *     press "Edit" first to reach fields that are already showing their
 *     values would be ceremony.
 *   · The password is a panel, because it has three fields nobody can read
 *     back and showing them permanently open invites a half-typed save.
 *   · A notification switch is a one-control form that posts the value it
 *     wants. No Save button anywhere near it: a matrix of twenty switches
 *     behind a single Save is a screen where people change one thing and
 *     navigate away.
 *
 * None of these authorises anything, and two of them are routinely refused:
 * a wrong current password, and a notification that cannot be switched off.
 * Both refusals come back from the server in its own words.
 * ───────────────────────────────────────────────────────────────────────── */

/** The timezones this product is actually operated in, plus UTC.
 *
 *  A full tz list is 400 entries of which 397 are noise for a Saudi
 *  operations team; the field is a `Select` rather than free text because a
 *  typo'd zone silently shifts every timestamp on every report. */
const TIMEZONES = [
  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
  { value: "Asia/Dubai", label: "Asia/Dubai (UTC+4)" },
  { value: "UTC", label: "UTC" },
];

/* ── Who you are ───────────────────────────────────────────────────────── */

/**
 * Name, both languages, interface language and timezone.
 *
 * Both names, deliberately. The product renders Arabic and English from the
 * same record and a user's own name is the one string nobody else can
 * transliterate for them — a screen that offered only the one matching the
 * current locale would leave the other half of the product showing a name
 * its owner never chose.
 *
 * Email and role are shown and locked, each with the reason: email is the
 * sign-in identity and changing it is an administrator's action, and a user
 * editing their own role is the first thing a permission model has to
 * refuse (FR-RBAC-02). Drawn as locked fields rather than omitted, because
 * a missing field reads as an oversight.
 */
export function IdentityForm({
  user,
  locale,
  t,
  back,
  error,
  children,
}: {
  user: PlatformUser;
  locale: Locale;
  t: T;
  back: string;
  error?: string;
  /** Anything the surrounding screen wants inside the same card — the
   *  avatar on the console, nothing on the portal. */
  children?: React.ReactNode;
}) {
  return (
    <form action={updateProfileAction} className="flex flex-col gap-4">
      <Context locale={locale} back={back} />
      {error ? <Note tone="bad">{error}</Note> : null}

      <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
        {children}

        <div className="grid min-w-0 flex-1 grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.displayName")}</FieldLabel>
            <Input name="name" value={user.name} required maxLength={120} autoComplete="name" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.displayNameAr")}</FieldLabel>
            <Input name="nameAr" value={user.nameAr} maxLength={120} />
          </label>

          <div className="flex flex-col gap-1.5">
            <FieldLabel hint={t("profile.emailLockedHint")}>{t("login.email")}</FieldLabel>
            <Locked>
              <span className="ident min-w-0 truncate text-ui text-ink-2">{user.email}</span>
            </Locked>
          </div>
          <div className="flex flex-col gap-1.5">
            <FieldLabel hint={t("profile.roleLockedHint")}>{t("users.role")}</FieldLabel>
            <Locked>
              <span className="min-w-0 truncate text-ui text-ink-2">
                {t(`roles.${user.role}`)}
              </span>
            </Locked>
          </div>

        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3.5">
        <Button type="submit" variant="primary">
          {t("common.save")}
        </Button>
        <p className="min-w-0 flex-1 text-meta leading-snug text-ink-3">
          {t("profile.identitySaveHint")}
        </p>
      </div>
    </form>
  );
}

/**
 * Interface language and timezone.
 *
 * A separate form from the identity card, posting to the same endpoint.
 * `PATCH /me` applies only the fields it receives, so these two are edited
 * and saved on their own — which matches where they sit on both screens and
 * avoids a Save button that quietly also commits a half-typed name.
 *
 * Changing the language here redirects to the same screen in that language.
 * The preference governs the next sign-in and every emailed report, but what
 * is on screen right now comes from the URL, and saving "العربية" onto an
 * English page looks exactly like a save that did not work.
 *
 * `children` is for anything the screen reports but cannot change — the
 * numeral system, which is deployment configuration.
 */
export function PreferencesForm({
  user,
  locale,
  t,
  back,
  error,
  children,
}: {
  user: PlatformUser;
  locale: Locale;
  t: T;
  back: string;
  error?: string;
  children?: React.ReactNode;
}) {
  return (
    <form action={updateProfileAction} className="flex flex-col gap-4">
      <Context locale={locale} back={back} />
      {error ? <Note tone="bad">{error}</Note> : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("profile.interfaceLanguageHint")}>
            {t("profile.interfaceLanguage")}
          </FieldLabel>
          <Select
            name="preferredLocale"
            value={user.locale}
            options={[
              { value: "en", label: "English" },
              { value: "ar", label: "العربية" },
            ]}
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("profile.timezoneHint")}>{t("profile.timezone")}</FieldLabel>
          <Select name="timezone" value={user.timezone} options={TIMEZONES} />
        </label>
      </div>

      {children}

      <div className="flex border-t border-border pt-3.5">
        <Button type="submit" variant="primary">
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

/** A field showing a value the owner may not change, with the padlock that
 *  says so. Same height and border as an `Input` so the grid does not
 *  jump — a locked field is a field, not an absence. */
function Locked({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-8 items-center gap-2 rounded-sm border border-border-subtle bg-sunken px-2.5">
      <IconLock className="size-3.5 shrink-0 text-muted" />
      {children}
    </div>
  );
}

/* ── Your password ─────────────────────────────────────────────────────── */

/**
 * Change your own password.
 *
 * The policy is stated above the fields rather than discovered by being
 * refused: twelve characters, not a common password, not all digits, not a
 * variation on your own email. The server enforces exactly that list, so
 * the sentence is the rule and not a summary of it.
 *
 * `autoComplete` is set so a password manager fills the current one and
 * offers to store the new one. Without `new-password` on both new fields a
 * manager will fill all three with the existing password, which is a
 * confusing way to fail.
 */
export function ChangePasswordPanel({
  locale,
  t,
  back,
  closeHref,
  error,
}: {
  locale: Locale;
  t: T;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("profile.changePassword")}
      hint={t("profile.changePasswordHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={changePasswordAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />

        <div className="grid max-w-xl grid-cols-1 gap-4">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.currentPassword")}</FieldLabel>
            <Input
              name="currentPassword"
              type="password"
              required
              autoComplete="current-password"
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("profile.passwordPolicy")}>
              {t("profile.newPassword")}
            </FieldLabel>
            <Input name="newPassword" type="password" required autoComplete="new-password" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.confirmPassword")}</FieldLabel>
            <Input name="confirmPassword" type="password" required autoComplete="new-password" />
          </label>
        </div>

        {/* Said before it happens, not discovered afterwards: the server ends
            every other session on success, which is the point of changing a
            password you think somebody else knows. */}
        <Note tone="accent">{t("profile.changePasswordSessions")}</Note>
        <Submit label={t("profile.changePassword")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Where you are signed in ───────────────────────────────────────────── */

/** The end-this-session control for one row, or an em dash for the row that
 *  is this session — see `revokeSessionAction` for why the current one is
 *  never offered. */
export function SessionRevoke({
  session,
  locale,
  t,
  back,
}: {
  session: UserSession;
  locale: Locale;
  t: T;
  back: string;
}) {
  if (session.current) return <span className="text-meta text-muted">—</span>;
  return (
    <ActionButton
      action={revokeSessionAction}
      fields={{ sessionId: session.id }}
      locale={locale}
      back={back}
      label={t("profile.signOutSession")}
      variant="quiet"
    />
  );
}

/** Everything but this one. */
export function RevokeOthers({
  locale,
  t,
  back,
  label,
}: {
  locale: Locale;
  t: T;
  back: string;
  label?: string;
}) {
  return (
    <ActionButton
      action={revokeOtherSessionsAction}
      fields={{}}
      locale={locale}
      back={back}
      label={label ?? t("profile.signOutOthers")}
      variant="danger"
    />
  );
}

/** One session row's device column, shared so the console and the portal
 *  describe a session identically. */
export function SessionDevice({
  session,
  locale,
  t,
}: {
  session: UserSession;
  locale: Locale;
  t: T;
}) {
  return (
    <span className="flex items-center gap-2.5">
      <IconDevice className="size-[17px] shrink-0 text-ink-3" />
      <span className="flex min-w-0 flex-col">
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="truncate text-ui text-ink">{session.device}</span>
          {session.current ? <Tag tone="accent">{t("profile.thisSession")}</Tag> : null}
        </span>
        <span className="truncate text-meta text-ink-3">
          {session.browser} · {locale === "ar" ? session.locationAr : session.location}
        </span>
      </span>
    </span>
  );
}

/* ── What you get told about ───────────────────────────────────────────── */

/**
 * One switch in the notification matrix (FR-COM-10).
 *
 * Posts the value it wants rather than "flip this", so a double press is
 * idempotent and two tabs cannot race. A locked row is drawn disabled with
 * the rule named in the row beside it; the server refuses the same keys, so
 * the disabling is a courtesy and not the control.
 */
export function PreferenceToggle({
  pref,
  channel,
  locale,
  t,
  back,
}: {
  pref: NotificationPreference;
  channel: "inApp" | "email";
  locale: Locale;
  t: T;
  back: string;
}) {
  const on = channel === "inApp" ? pref.inApp : pref.email;
  const channelLabel = t(channel === "inApp" ? "profile.inApp" : "profile.email");
  const label = `${locale === "ar" ? pref.labelAr : pref.label} — ${channelLabel}`;

  return (
    <form action={setNotificationPreferenceAction} className="contents">
      <Context locale={locale} back={back} />
      <input type="hidden" name="key" value={pref.id} />
      <input type="hidden" name="channel" value={channel === "inApp" ? "in_app" : "email"} />
      <input type="hidden" name="on" value={on ? "0" : "1"} />
      <Toggle
        submit
        on={on}
        label={label}
        disabled={pref.locked}
        title={pref.locked ? t("profile.lockedPrefHint") : undefined}
      />
    </form>
  );
}

/** The whole matrix, minus the table chrome the two screens draw
 *  differently. Kept as one component so the two screens cannot drift on
 *  which rows are lockable. */
export function PreferenceRow({
  pref,
  locale,
  t,
  back,
}: {
  pref: NotificationPreference;
  locale: Locale;
  t: T;
  back: string;
}) {
  return (
    <>
      <PreferenceToggle pref={pref} channel="inApp" locale={locale} t={t} back={back} />
      <PreferenceToggle pref={pref} channel="email" locale={locale} t={t} back={back} />
    </>
  );
}

/* ── A value this screen reports but cannot change ─────────────────────── */

/**
 * A setting that comes from the deployment, not from a row in a table.
 *
 * Session lifetimes, the retention period, the platform's MFA floor: these
 * are read from `django.conf.settings`, which is to say from environment
 * variables and a settings module under version control. There is no
 * endpoint that writes them, by design — a session policy somebody can
 * lower from a web page is not much of a session policy.
 *
 * So the screen shows the live value and says where it comes from, instead
 * of a `Select` that would imply a choice. The point the settings screen
 * exists to make is "these are configuration, not code constants", and a
 * value read back from the running process makes it better than an input
 * would.
 */
export function Deployed({
  children,
  t,
}: {
  children: React.ReactNode;
  t: T;
}) {
  return (
    <span
      className="inline-flex items-center gap-2 rounded-sm border border-border-subtle bg-sunken px-2.5 py-1"
      title={t("settings.deployedHint")}
    >
      <IconLock className="size-3.5 shrink-0 text-muted" />
      <span className="text-ui font-medium text-ink-2">{children}</span>
    </span>
  );
}
