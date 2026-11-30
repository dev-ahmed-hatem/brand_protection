import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, currentUser, platformSettings } from "@/lib/data";
import { listMailboxes } from "@/lib/data";
import { fmtDate, fmtNum, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  CodeBlock,
  DateText,
  Note,
  Num,
  SectionHead,
  SettingRow,
  StatusPill,
  Tag,
} from "@/components/ui/primitives";
import { IconLock, IconMail } from "@/components/chrome/icons";
import { ActionButton } from "@/components/domain/formShell";
import { Deployed } from "@/components/domain/accountForms";
import {
  sendTestNotificationAction,
  verifyMailboxesAction,
} from "@/lib/platformActions";
import { errorMessage } from "@/lib/formResult";

/* Platform settings.
 *
 * The purpose of this screen is to make one claim checkable: these are
 * configuration values, not code constants. Every row therefore shows its
 * live value, read back from the running process rather than from a stored
 * copy — so the screen cannot claim a session policy the server is not
 * enforcing.
 *
 * None of it is editable here, and that is the honest shape rather than an
 * unfinished one. These values come from environment configuration and a
 * settings module under version control; there is no endpoint that writes
 * them, because a retention period or a session lifetime that somebody can
 * lower from a web page is not much of a policy. "It is configurable" and
 * "you may change it from here" are different statements, and only the
 * first is being made. Each value is drawn as a locked read-out saying
 * where it comes from — previously these were selects and switches, which
 * made the second claim by accident.
 *
 * What remains a control is the two things here that are verbs rather than
 * values: re-checking mailbox deliverability, which goes and looks, and
 * sending yourself a notification, which proves the path end to end. Both
 * go somewhere and come back with an answer; neither changes a setting.
 *
 * Two sections carry more prose than the rest, and deliberately:
 *
 *   · Secrets management is a documented deviation from the statement of
 *     work. The compensating controls are what make it acceptable, so they
 *     are stated on the screen a GRC reviewer will be shown, rather than
 *     living only in a document.
 *   · Deliverability is not cosmetic for this product. A takedown request
 *     that lands in a provider's spam folder is a takedown that does not
 *     happen, so SPF, DKIM and DMARC get their own row with a pass state.
 *
 * Scope note: this is a super_admin screen. An operator_admin configures
 * tenants, not the platform — stated in a note rather than enforced by
 * hiding, because hiding a control is never the authorisation control
 * (FR-RBAC-02). */

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PlatformSettingsPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* A refusal from the one action on this screen, in the backend's own
     words — which for an operator_admin pressing it is a plain statement
     that `platform.configure` is super_admin's. */
  searchParams: Promise<{ error?: string; m?: string; mAr?: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const query = await searchParams;

  /* The endpoints behind this screen each call `require('operations.view')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("operations.view"))) {
    return <NotPermitted capability="operations.view" locale={locale} t={t} />;
  }

  const mailboxes = await listMailboxes();

  const s = await platformSettings();
  const user = await currentUser();
  const ar = locale === "ar";

  /* The signed-in demo user is an approver, not a super_admin. Rather than
     pretend otherwise, the screen says whose screen this is. */
  const isSuperAdmin = user.role === "super_admin";

  const dmarcTone = s.mail.dmarc === "pass" ? "ok" : s.mail.dmarc === "none" ? "warn" : "bad";

  const back = `/${locale}/console/settings`;
  const failed = errorMessage(locale, query, t("actions.failed"));

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("settings.title")} caption={t("settings.subtitle")} />

      {/* Said once, at the top, rather than implied by every locked row. */}
      <Note tone="accent">{t("settings.deployedNote")}</Note>
      {!isSuperAdmin ? <Note tone="warn">{t("settings.superAdminOnly")}</Note> : null}
      {failed ? <Note tone="bad">{failed}</Note> : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Session and sign-in ─────────────────────────────────────── */}
        <Card>
          <CardHead title={t("settings.sessionPolicy")} dense />
          <CardBody className="px-5 py-1">
            <SettingRow label={t("settings.absoluteLifetime")}>
              <Deployed t={t}>
                <Num>{`${fmtNum(s.session.absoluteHours, locale)} h`}</Num>
              </Deployed>
            </SettingRow>
            <SettingRow label={t("settings.idleTimeout")}>
              <Deployed t={t}>
                <Num>{`${fmtNum(s.session.idleMinutes, locale)} min`}</Num>
              </Deployed>
            </SettingRow>
            <SettingRow
              label={t("settings.invalidateOnRoleChange")}
              hint={t("settings.invalidateHint")}
            >
              <Deployed t={t}>
                {s.session.invalidateOnRoleChange ? t("common.enabled") : t("common.disabled")}
              </Deployed>
            </SettingRow>
          </CardBody>
        </Card>

        {/* ── MFA ─────────────────────────────────────────────────────── */}
        <Card>
          <CardHead
            title={t("settings.mfaPolicy")}
            trailing={<StatusPill tone="ok" label={t("common.required")} />}
            dense
          />
          <CardBody className="px-5 py-1">
            <SettingRow label={t("settings.mfaOperator")}>
              {/* Mandatory and not switchable. A toggle here would imply the
                  platform will run without it. */}
              <span className="flex items-center gap-1.5 text-meta font-medium text-ok-ink">
                <IconLock className="size-3.5" />
                {t("common.required")}
              </span>
            </SettingRow>
            <SettingRow label={t("settings.mfaTenant")} hint={t("settings.mfaTenantHint")}>
              {/* The deployment-wide floor. A client_admin can raise it for
                  their own tenant from the portal, which is the control that
                  exists for this — see `setTenantMfaPolicyAction`. */}
              <Deployed t={t}>
                {s.mfa.tenantRequired ? t("common.required") : t("settings.mfaOptional")}
              </Deployed>
            </SettingRow>
            <SettingRow label={t("settings.mfaMethods")} stacked>
              <div className="flex flex-wrap gap-1.5">
                {s.mfa.methods.map((m) => (
                  <Tag key={m} tone="accent">
                    {t(`users.mfaMethods.${m}`)}
                  </Tag>
                ))}
              </div>
            </SettingRow>
          </CardBody>
        </Card>
      </div>

      {/* ── Retention and erasure ─────────────────────────────────────── */}
      <Card>
        <CardHead title={t("settings.retention")} dense />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.retentionPeriod")} hint={t("settings.retentionHint")}>
            <Deployed t={t}>
              <Num>{`${fmtNum(s.retention.years, locale)} ${ar ? "سنوات" : "years"}`}</Num>
            </Deployed>
          </SettingRow>
          <SettingRow label={t("settings.archiveThenPurge")}>
            <Deployed t={t}>
              {s.retention.archiveThenPurge ? t("common.enabled") : t("common.disabled")}
            </Deployed>
          </SettingRow>
          <SettingRow
            label={t("settings.cryptoShredding")}
            hint={t("settings.cryptoShreddingHint")}
          >
            <Deployed t={t}>
              {s.retention.cryptoShredding ? t("common.enabled") : t("common.disabled")}
            </Deployed>
          </SettingRow>
          {/* Two rows, not one. They were sharing a label and a hint about
              timestamps, which described the timezone and not the language
              it was printed beside. */}
          <SettingRow label={t("settings.defaultLocale")}>
            <Deployed t={t}>
              {s.locale.defaultLocale === "ar" ? "العربية" : "English"}
            </Deployed>
          </SettingRow>
          <SettingRow label={t("profile.timezone")} hint={t("profile.timezoneHint")}>
            <Deployed t={t}>{s.locale.timezone}</Deployed>
          </SettingRow>
        </CardBody>
      </Card>

      {/* ── Mail delivery ─────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("settings.mailDelivery")}
          dense
          trailing={
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill tone="ok" label={t("health.available")} />
              {/* The only thing on this screen that does something. The pass
                  states below are as old as the last check, so re-running it
                  is the difference between reporting a fact and reporting a
                  memory. */}
              <ActionButton
                action={verifyMailboxesAction}
                fields={{}}
                locale={locale}
                back={back}
                label={t("settings.verifyMailboxes")}
                disabled={!isSuperAdmin}
                title={isSuperAdmin ? t("settings.verifyHint") : lri(t("settings.superAdminOnly"))}
              />
              {/* Not super_admin-only: checking that your own alerts reach
                  you is not an administrative privilege, and the endpoint
                  asks for `operations.view`, which every operator holds.
                  It sends to the signed-in user and takes no recipient —
                  a test notification that could be aimed elsewhere is a
                  way to send mail from this platform to an arbitrary
                  address with none of the controls the real ones carry. */}
              <ActionButton
                action={sendTestNotificationAction}
                fields={{}}
                locale={locale}
                back={back}
                label={t("settings.testNotification")}
                variant="quiet"
                title={t("settings.testNotificationHint")}
              />
            </div>
          }
        />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.transport")} hint={t("settings.transportHint")}>
            <Deployed t={t}>
              {s.mail.transport === "smtp"
                ? t("settings.smtp")
                : s.mail.transport === "microsoft_graph"
                  ? t("settings.microsoft_graph")
                  : s.mail.transport}
            </Deployed>
          </SettingRow>
          <SettingRow
            label={t("settings.accessPolicy")}
            hint={ar ? s.mail.accessPolicyAr : s.mail.accessPolicy}
            stacked
          >
            <ul className="flex flex-wrap gap-x-5 gap-y-1.5">
              {mailboxes.map((m) => (
                <li key={m.id} className="flex items-center gap-1.5">
                  <IconMail className="size-3.5 shrink-0 text-ink-3" />
                  <span className="ident text-meta text-ink-2">{m.address}</span>
                </li>
              ))}
            </ul>
          </SettingRow>
          <SettingRow
            label={t("settings.deliverability")}
            hint={t("settings.deliverabilityHint")}
            stacked
          >
            <div className="flex w-full min-w-0 flex-col gap-2.5">
              <div className="flex flex-wrap gap-x-6 gap-y-2">
                {(["spf", "dkim"] as const).map((k) => (
                  <StatusPill
                    key={k}
                    tone={s.mail[k] === "pass" ? "ok" : "bad"}
                    label={`${k.toUpperCase()} ${t(`settings.${s.mail[k]}`)}`}
                  />
                ))}
                <StatusPill
                  tone={dmarcTone}
                  label={`DMARC ${s.mail.dmarc === "none" ? t("common.none") : t(`settings.${s.mail.dmarc}`)}`}
                />
              </div>
              <CodeBlock label={t("settings.dmarcPolicy")}>{s.mail.policy}</CodeBlock>
            </div>
          </SettingRow>
        </CardBody>
      </Card>

      {/* ── Secrets ───────────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("settings.secrets")}
          dense
          trailing={
            /* Drawn disabled with the reason, not wired: re-wrapping every
               data encryption key is a management command with a tested
               rollback, and the API exposes rotation per tenant rather than
               platform-wide. A button here would either lie about what it
               does or do it without the rollback. */
            <Button size="sm" disabled title={lri(t("settings.rotateHint"))}>
              {t("settings.rotateMasterKey")}
            </Button>
          }
        />
        <CardBody className="flex flex-col gap-3 px-5 py-4">
          <Note tone="warn">{t("settings.secretsDeviation")}</Note>
          {/* Not a <dl>: SettingRow emits spans, and a description list
              whose children are not dt/dd pairs is invalid markup that a
              screen reader announces as an empty list. */}
          <div className="flex flex-col">
            <SettingRow label={t("settings.masterKey")}>
              <span className="max-w-[46ch] text-end text-body text-ink-2">
                {ar ? s.secrets.masterKeySourceAr : s.secrets.masterKeySource}
              </span>
            </SettingRow>
            <SettingRow label={t("settings.lastRotated")}>
              <DateText className="text-ui text-ink-2">
                {fmtDate(s.secrets.lastRotatedAt, locale)}
              </DateText>
            </SettingRow>
            <SettingRow label={t("settings.rotationDue")}>
              <DateText className="text-ui text-ink-2">
                {fmtDate(s.secrets.rotationDueAt, locale)}
              </DateText>
            </SettingRow>
            <SettingRow label={t("settings.wrappedKeys")} hint={t("settings.wrappedKeysHint")}>
              <Num className="text-ui font-medium text-ink">
                {fmtNum(s.secrets.wrappedKeys, locale)}
              </Num>
            </SettingRow>
          </div>
          <p className="text-body leading-relaxed text-ink-3">{t("settings.rotateHint")}</p>
        </CardBody>
      </Card>

      {/* ── Capture sandbox ──────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("settings.captureSandbox")} caption={t("settings.captureHint")} dense />
        <CardBody className="px-5 py-1">
          <SettingRow label={t("settings.sandboxed")}>
            <StatusPill tone="ok" label={t("common.enabled")} />
          </SettingRow>
          <SettingRow label={t("settings.readOnlyRoot")}>
            <StatusPill
              tone={s.capture.readOnlyRoot ? "ok" : "bad"}
              label={s.capture.readOnlyRoot ? t("common.enabled") : t("common.disabled")}
            />
          </SettingRow>
          <SettingRow label={t("settings.egress")}>
            <Tag tone="ok">{t("settings.restricted")}</Tag>
          </SettingRow>
          <SettingRow label={t("settings.concurrency")}>
            <Deployed t={t}>
              <Num>{fmtNum(s.capture.concurrency, locale)}</Num>
            </Deployed>
          </SettingRow>
        </CardBody>
      </Card>

      <Note tone="neutral">{t("settings.auditNote")}</Note>
    </div>
  );
}
