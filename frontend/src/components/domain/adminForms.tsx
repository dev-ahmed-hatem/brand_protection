import type { Locale, T } from "@/i18n";
import type { Tenant, TenantLifecycle } from "@/lib/types";
import type { PackageRow, QuotaRow } from "@/lib/data";
import {
  Button,
  FieldLabel,
  Input,
  Note,
  Select,
  Tag,
  Textarea,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import {
  destroyKeysAction,
  overrideQuotaAction,
  patchTenantAction,
  recordBrandAuthorisationAction,
  setLifecycleAction,
} from "@/lib/tenantActions";
import { inviteUserAction, setRoleAction, suspendUserAction } from "@/lib/userActions";

/* ─────────────────────────────────────────────────────────────────────────
 * Administering a client, and the people who reach it.
 *
 * These wear the frame in `formShell.tsx`. What is here is the content of
 * each decision, and three of them are unlike anything else in the product:
 *
 *   · The escalation timeout policy is the one setting that decides whether
 *     the platform may act against a live site with nobody watching
 *     (FR-ESC-07). Its warning is not decoration — it is the control.
 *   · A quota override is a commercial decision, so it demands a reason and
 *     the history is rendered under the limit it belongs to.
 *   · Crypto-shredding has nothing behind it. It is given a type-the-name
 *     gate rather than a confirm button, because a confirm button is a
 *     thing people click without reading.
 *
 * Nothing here authorises anything. `tenant.manage`, `quota.override`,
 * `platform.configure` and `tenant_key.destroy` are checked on every call,
 * and the lifecycle machine refuses an illegal move whatever was drawn
 * (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

const CADENCES = ["hourly", "every_6h", "every_12h", "daily", "weekly"] as const;
const TIMEZONES = [
  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
  { value: "Asia/Dubai", label: "Asia/Dubai (UTC+4)" },
  { value: "UTC", label: "UTC" },
];
const HOLDS = [15, 30, 45, 60];

/* ── Configuration ─────────────────────────────────────────────────────── */

/**
 * Name, sector, language, timezone and retention.
 *
 * Both names and both sectors, for the reason the profile screen takes both
 * names: the product renders Arabic and English from their own fields, and
 * a client's own name is not ours to transliterate.
 */
export function TenantConfigPanel({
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
  return (
    <Panel
      title={t("admin.configuration")}
      hint={t("admin.configurationHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={patchTenantAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenant.id} />
        <input type="hidden" name="panel" value="config" />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.tenantName")}</FieldLabel>
            <Input name="name" value={tenant.name} required maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.tenantNameAr")}</FieldLabel>
            <Input name="nameAr" value={tenant.nameAr} maxLength={160} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.sector")}</FieldLabel>
            <Input name="sector" value={tenant.sector} maxLength={120} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.sectorAr")}</FieldLabel>
            <Input name="sectorAr" value={tenant.sectorAr} maxLength={120} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.tenantLocaleHint")}>
              {t("admin.tenantLocale")}
            </FieldLabel>
            <Select
              name="tenantLocale"
              value={tenant.locale}
              options={[
                { value: "en", label: "English" },
                { value: "ar", label: "العربية" },
              ]}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.tenantTimezoneHint")}>
              {t("profile.timezone")}
            </FieldLabel>
            <Select name="timezone" value={tenant.timezone} options={TIMEZONES} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.defaultCadence")}</FieldLabel>
            <Select
              name="defaultCadence"
              value={tenant.cadence}
              options={CADENCES.map((c) => ({ value: c, label: t(`admin.${c}`) }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.retentionTenantHint")}>
              {t("settings.retentionPeriod")}
            </FieldLabel>
            <Input
              name="retentionYears"
              value={String(tenant.retentionYears)}
              inputMode="numeric"
              mono
            />
          </label>
        </div>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/**
 * The hold timer, the timeout policy and four-eyes.
 *
 * Separated from the rest of the configuration because this is the panel
 * where the specification's one genuine contradiction lives: the default is
 * to hold indefinitely, `auto_proceed` exists and is off, and turning it on
 * means the platform may act against a live site when a hold expires with
 * nobody having answered. The warning stays visible while the control is.
 */
export function EscalationPolicyPanel({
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
  return (
    <Panel
      title={t("admin.escalation")}
      hint={t("admin.escalationHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={patchTenantAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenant.id} />
        <input type="hidden" name="panel" value="escalation" />
        {/* Says "this form is editing four-eyes", so an unticked box is read
            as false rather than as absent. */}
        <input type="hidden" name="editsFourEyes" value="1" />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.holdTimerHint")}>{t("admin.holdTimer")}</FieldLabel>
            <Select
              name="holdMinutes"
              value={String(tenant.holdMinutes)}
              options={HOLDS.map((m) => ({ value: String(m), label: `${m} min` }))}
            />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.timeoutPolicy")}</FieldLabel>
            <Select
              name="timeoutPolicy"
              value={tenant.timeoutPolicy}
              options={[
                { value: "hold_indefinitely", label: t("admin.holdIndefinitely") },
                { value: "auto_proceed", label: t("admin.autoProceed") },
              ]}
            />
          </label>
        </div>

        <Note tone="warn">{t("admin.timeoutWarning")}</Note>

        <label className="flex items-baseline gap-2">
          <input
            type="checkbox"
            name="fourEyesRequired"
            value="1"
            defaultChecked={tenant.fourEyesRequired}
            className="accent-accent"
          />
          <span className="flex min-w-0 flex-col">
            <span className="text-ui text-ink">{t("admin.fourEyes")}</span>
            <span className="text-meta leading-snug text-ink-3">
              {t("review.groups.approvalsHint")}
            </span>
          </span>
        </label>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Lifecycle ─────────────────────────────────────────────────────────── */

/**
 * Move a tenant through its lifecycle (FR-TEN-05).
 *
 * The options come from the server's own table, so this is the legal moves
 * from where the tenant actually is rather than a guess at them. A closed
 * tenant has none, and the panel says why rather than showing an empty list:
 * closing is final because the tenant may have been crypto-shredded.
 */
export function LifecyclePanel({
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
  const options = tenant.lifecycleOptions;

  return (
    <Panel
      title={t("admin.lifecycle")}
      hint={t("admin.lifecycleHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      {options.length === 0 ? (
        <Note tone="neutral">{t("admin.lifecycleFinal")}</Note>
      ) : (
        <form action={setLifecycleAction} className="flex flex-col gap-4">
          <Context locale={locale} back={back} />
          <input type="hidden" name="tenantId" value={tenant.id} />

          <fieldset className="flex flex-col gap-2">
            <legend className="label mb-1">{t("admin.lifecycleMoveTo")}</legend>
            {options.map((state, i) => (
              <label key={state} className="flex items-baseline gap-2">
                <input
                  type="radio"
                  name="lifecycle"
                  value={state}
                  defaultChecked={i === 0}
                  className="accent-accent"
                />
                <span className="flex min-w-0 flex-col">
                  <span className="text-ui text-ink">{t(`admin.${state}`)}</span>
                  <span className="text-meta leading-snug text-ink-3">
                    {t(`admin.lifecycleMeans.${state}`)}
                  </span>
                </span>
              </label>
            ))}
          </fieldset>

          {options.includes("closed" as TenantLifecycle) ? (
            <Note tone="warn">{t("admin.closingIsFinal")}</Note>
          ) : null}

          <Submit label={t("admin.applyLifecycle")} t={t} closeHref={closeHref} />
        </form>
      )}
    </Panel>
  );
}

/* ── Quotas ────────────────────────────────────────────────────────────── */

/**
 * Override one limit, with a reason (FR-QTA-02/03).
 *
 * The package value is shown beside the field rather than only in the table
 * above, because the decision being made is "different from the package by
 * this much" and the number it differs from is half of that sentence.
 */
export function QuotaOverridePanel({
  tenantId,
  quota,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenantId: string;
  quota: QuotaRow;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("admin.override")}
      hint={t(`admin.limits.${quota.key}`)}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={overrideQuotaAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />
        <input type="hidden" name="limitName" value={quota.key} />

        <div className="flex flex-wrap items-end gap-4">
          <label className="flex max-w-[14rem] flex-1 flex-col gap-1.5">
            <FieldLabel hint={t("admin.newValueHint")}>{t("admin.newValue")}</FieldLabel>
            <Input name="newValue" value={quota.effectiveValue} required mono />
          </label>
          <span className="flex items-center gap-2 pb-1.5">
            <span className="label">{t("admin.packageLimit")}</span>
            <Tag mono>{quota.packageValue}</Tag>
          </span>
        </div>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("admin.overrideReasonHint")}>{t("admin.reason")}</FieldLabel>
          <Textarea name="reason" rows={3} required maxLength={1000} />
        </label>

        <Submit label={t("admin.override")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Brand authorisation ───────────────────────────────────────────────── */

/**
 * Record the authorisation that makes takedowns lawful (FR-TEN-06).
 *
 * Takedown submission is blocked for a tenant with nothing on file, and
 * that is the right default: asserting somebody else's trade mark to a
 * registrar on no authority is what this field exists to prevent.
 *
 * The hash rather than an upload. The document lives in the client's own
 * contract file; what this record needs to say is *which* document, and a
 * SHA-256 says that without this product becoming a document store it has
 * no retention policy for.
 */
export function BrandAuthorisationPanel({
  tenantId,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenantId: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("admin.brandSeed")}
      hint={t("admin.brandSeedHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={recordBrandAuthorisationAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.authorisingParty")}</FieldLabel>
            <Input name="authorisingParty" required maxLength={200} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.authorisingPartyAr")}</FieldLabel>
            <Input name="authorisingPartyAr" maxLength={200} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.documentName")}</FieldLabel>
            <Input name="documentName" required maxLength={200} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.documentHashHint")}>
              {t("admin.documentHash")}
            </FieldLabel>
            <Input name="documentSha256" mono maxLength={64} />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("admin.effectiveFrom")}</FieldLabel>
            <Input name="effectiveFrom" type="text" placeholder="2026-01-31" required mono />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("admin.expiresHint")}>{t("admin.expires")}</FieldLabel>
            <Input name="expiresAt" type="text" placeholder="2027-01-31" mono />
          </label>
        </div>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Crypto-shredding ──────────────────────────────────────────────────── */

/**
 * Destroy a tenant's keys, permanently (FR-FDB-08).
 *
 * There is nothing behind this. Every piece of that tenant's evidence and
 * every encrypted field becomes unreadable, and no backup helps because the
 * key is what was destroyed. The server requires a reason and refuses while
 * the tenant is still active; the gate here is that the operator types the
 * tenant's own short name, because a confirm button is a thing people click
 * without reading and this is not an action to click through.
 */
export function DestroyKeysPanel({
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
  return (
    <Panel
      title={t("admin.destroyKeys")}
      hint={t("admin.destroyKeysHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={destroyKeysAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenant.id} />
        <input type="hidden" name="shortName" value={tenant.shortName} />

        <Note tone="bad">{t("admin.destroyWarning")}</Note>

        <label className="flex flex-col gap-1.5">
          <FieldLabel>{t("admin.reason")}</FieldLabel>
          <Textarea name="reason" rows={2} required maxLength={1000} />
        </label>

        <label className="flex max-w-sm flex-col gap-1.5">
          <FieldLabel hint={t("admin.typeToConfirmHint", { name: tenant.shortName })}>
            {t("admin.typeToConfirm")}
          </FieldLabel>
          <Input name="confirm" required mono autoComplete="off" />
        </label>

        <Submit
          label={t("admin.destroyKeys")}
          t={t}
          closeHref={closeHref}
          variant="danger"
        />
      </form>
    </Panel>
  );
}

/* ── People ────────────────────────────────────────────────────────────── */

/**
 * Invite somebody (FR-ADM-09).
 *
 * `roles` and `tenants` are what this inviter may actually grant, decided
 * by the screen that renders the panel: the console offers every role and
 * every tenant, the portal offers two client roles and no tenant choice at
 * all. The server narrows a client_admin's invitation regardless, so the
 * shorter form is a convenience rather than the control.
 */
export function InviteUserPanel({
  roles,
  tenants,
  scope,
  tenantId,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  roles: readonly string[];
  tenants?: Tenant[];
  scope: "operator" | "tenant";
  /** Fixed for the portal, chosen for the console. */
  tenantId?: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("users.invite")}
      hint={t("users.inviteHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={inviteUserAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        {tenantId ? <input type="hidden" name="tenantId" value={tenantId} /> : null}
        {tenants ? null : <input type="hidden" name="scope" value={scope} />}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("login.email")}</FieldLabel>
            <Input name="email" type="email" required autoComplete="off" mono />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.displayName")}</FieldLabel>
            <Input name="name" required maxLength={120} autoComplete="off" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("profile.displayNameAr")}</FieldLabel>
            <Input name="nameAr" maxLength={120} autoComplete="off" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("users.roleHint")}>{t("users.role")}</FieldLabel>
            <Select
              name="role"
              required
              options={roles.map((r) => ({ value: r, label: t(`roles.${r}`) }))}
            />
          </label>

          {/* The console picks a tenant and the scope follows from it: a
              tenant means a portal user, no tenant means operator staff.
              Two controls for one decision would let them disagree. */}
          {tenants ? (
            <label className="flex flex-col gap-1.5 sm:col-span-2">
              <FieldLabel hint={t("users.scopeHint")}>{t("cases.tenant")}</FieldLabel>
              <Select
                name="tenantId"
                options={[
                  { value: "", label: t("users.operatorStaff") },
                  ...tenants.map((x) => ({
                    value: x.id,
                    label: locale === "ar" ? x.nameAr : x.name,
                  })),
                ]}
              />
            </label>
          ) : null}
        </div>

        <Note tone="accent">{t("users.inviteLinkNote")}</Note>
        <Submit label={t("users.invite")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** Change somebody's role. */
export function RolePanel({
  userId,
  current,
  roles,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  userId: string;
  current: string;
  roles: readonly string[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("users.changeRole")}
      hint={t("users.changeRoleHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={setRoleAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="userId" value={userId} />

        <label className="flex max-w-sm flex-col gap-1.5">
          <FieldLabel>{t("users.role")}</FieldLabel>
          <Select
            name="role"
            value={current}
            options={roles.map((r) => ({ value: r, label: t(`roles.${r}`) }))}
          />
        </label>

        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** Suspend an account, with an optional reason. */
export function SuspendPanel({
  userId,
  name,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  userId: string;
  name: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("users.suspend")}
      hint={t("users.suspendHint", { name })}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={suspendUserAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="userId" value={userId} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("users.suspendReasonHint")}>{t("admin.reason")}</FieldLabel>
          <Textarea name="reason" rows={2} maxLength={1000} />
        </label>

        <Note tone="warn">{t("users.suspendSessions")}</Note>
        <Submit label={t("users.suspend")} t={t} closeHref={closeHref} variant="danger" />
      </form>
    </Panel>
  );
}

/**
 * What happened to an invitation, said once, immediately after sending.
 *
 * Two outcomes, and they are different facts rather than one message with a
 * detail. The platform emails the link; when that worked, the invitee has it
 * and there is nothing for the operator to do. When it did not — no mailbox
 * configured, a transport that refused, or a development deployment on the
 * mock — the link is shown here, because the screen that produced it is then
 * the only place it exists and an invitation nobody can act on is worse than
 * none.
 *
 * `token` is absent in the first case by construction: the endpoint returns it
 * only when delivery failed or DEBUG is on. So this component cannot show a
 * credential that is already in somebody's inbox, which is the property that
 * keeps it from being a convenience that leaks.
 */
export function InviteIssued({
  email,
  token,
  locale,
  t,
}: {
  email: string;
  /** Only present when the email did not go out. */
  token?: string;
  locale: Locale;
  t: T;
}) {
  if (!token) {
    return <Note tone="good">{t("users.inviteSent", { email })}</Note>;
  }

  return (
    <Note tone="warn">
      <span className="flex min-w-0 flex-col gap-1">
        <span>{t("users.invited", { email })}</span>
        <code className="ident block overflow-x-auto whitespace-nowrap rounded-xs bg-surface px-2 py-1 text-meta text-ink-2">
          {`/${locale}/accept-invite?token=${token}`}
        </code>
        <span className="text-meta text-ink-3">{t("users.inviteLinkHint")}</span>
      </span>
    </Note>
  );
}

/* ── Onboarding ────────────────────────────────────────────────────────── */

/** The package tiers, as the platform actually defines them. */
export function PackageChoice({
  packages,
  locale,
  t,
}: {
  packages: PackageRow[];
  locale: Locale;
  t: T;
}) {
  return (
    <fieldset className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <legend className="label mb-2">{t("admin.package")}</legend>
      {packages.map((p) => (
        <label
          key={p.id}
          className="flex cursor-pointer flex-col gap-2 rounded-sm border border-border bg-surface p-3 hover:border-border-strong has-[:checked]:border-accent has-[:checked]:bg-accent-subtle"
        >
          <span className="flex items-baseline gap-2">
            <input
              type="radio"
              name="packageTier"
              value={p.tier}
              /* By tier, not by position: the endpoint returns them in its
                 own order, and selecting the middle card put Enterprise
                 on by default. */
              defaultChecked={p.tier === "pro" || packages.length === 1}
              className="accent-accent"
            />
            <span className="text-ui font-medium text-ink">
              {locale === "ar" ? p.nameAr : p.name}
            </span>
          </span>
          <dl className="flex flex-col gap-0.5">
            {Object.entries(p.limits).map(([key, value]: [string, string]) => (
              <div key={key} className="flex items-baseline justify-between gap-2">
                <dt className="text-meta text-ink-3">{t(`admin.limits.${key}`)}</dt>
                <dd className="num text-meta font-medium text-ink-2">{value}</dd>
              </div>
            ))}
          </dl>
          {/* Advertised but not delivered in this engagement (RISK-04).
              Held as data on the package so it can be said rather than
              quietly omitted from a tier somebody is being sold. */}
          {p.roadmapFeatures.length ? (
            <p className="text-micro leading-snug text-med-ink">
              {t("admin.roadmapOnly")}: {p.roadmapFeatures.join(", ")}
            </p>
          ) : null}
        </label>
      ))}
    </fieldset>
  );
}

/** The onboarding form's submit row, with what happens next stated. */
export function OnboardSubmit({ t }: { t: T }) {
  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
      <Button type="submit" variant="primary" size="lg">
        {t("admin.createTenant")}
      </Button>
      <p className="min-w-0 flex-1 text-meta leading-snug text-ink-3">
        {t("admin.createTenantHint")}
      </p>
    </div>
  );
}
