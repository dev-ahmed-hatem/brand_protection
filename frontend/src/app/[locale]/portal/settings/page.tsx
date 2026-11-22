import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { currentPortalUser, listCcLists, notifyPrefs, portalTenantId } from "@/lib/data";
import { tenantById } from "@/lib/mock/tenants";
import { fmtDate } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  DateText,
  Note,
  SectionHead,
  Select,
  SettingRow,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  Toggle,
} from "@/components/ui/primitives";
import { IconLock, IconMail, IconPlus } from "@/components/chrome/icons";

/* Tenant settings.
 *
 * Three things a client_admin genuinely controls: how their team is
 * notified, which language we write to them in (FR-COM-08), and who
 * receives each report type. Nothing else — cadence, quotas and escalation
 * policy are the operator's, and showing them here greyed out would invite
 * a conversation about why they cannot be changed.
 *
 * The "needs your decision" notification row is locked, the same way the
 * operator's escalation rows are. A client who has switched off the one
 * notification that asks them to classify an asset or confirm a remediation
 * has switched off the part of the service that needs them.
 *
 * Report recipient changes take effect from the next issued report. An
 * issued report is immutable and is never re-sent to a newly added address,
 * so the screen says that rather than letting someone add themselves and
 * wait for last month's report to arrive.
 */

const REPORT_TYPES = ["monthly", "quarterly", "incident", "takedown_update"] as const;

export default async function PortalSettingsPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const ar = locale === "ar";

  const user = currentPortalUser();
  const tenant = tenantById(portalTenantId);
  const prefs = notifyPrefs("tenant");
  const lists = listCcLists(portalTenantId);

  return (
    <div className="flex flex-col gap-5">
      <SectionHead title={t("portal.settingsTitle")} caption={t("portal.settingsSubtitle")} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {/* ── Correspondence ─────────────────────────────────────────── */}
        <Card>
          <CardHead title={t("portal.correspondenceLanguage")} dense />
          <CardBody className="px-5 py-1">
            <SettingRow
              label={t("portal.correspondenceLanguage")}
              hint={t("portal.correspondenceLanguageHint")}
            >
              <Select
                value={user.locale}
                className="w-[150px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("reports.language")}>
              <Select
                value={user.locale}
                className="w-[150px]"
                options={[
                  { value: "en", label: "English" },
                  { value: "ar", label: "العربية" },
                ]}
              />
            </SettingRow>
            <SettingRow label={t("profile.timezone")} hint={t("profile.timezoneHint")}>
              <Select
                value={tenant.id === portalTenantId ? "Asia/Riyadh" : "UTC"}
                className="w-[180px]"
                options={[
                  { value: "Asia/Riyadh", label: "Asia/Riyadh (UTC+3)" },
                  { value: "UTC", label: "UTC" },
                ]}
              />
            </SettingRow>
          </CardBody>
        </Card>

        {/* ── Your own account ───────────────────────────────────────── */}
        <Card>
          <CardHead title={t("portal.profileTitle")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-ui leading-relaxed text-ink-2">{t("portal.profileSubtitle")}</p>
            <div className="flex flex-wrap gap-2">
              <Link
                href={`/${locale}/portal/profile`}
                className="t-fast inline-flex items-center gap-1.5 text-ui font-medium text-accent-text hover:underline"
              >
                {t("portal.profileTitle")}
              </Link>
              <span aria-hidden className="text-border-strong">
                ·
              </span>
              <Link
                href={`/${locale}/portal/users`}
                className="t-fast inline-flex items-center gap-1.5 text-ui font-medium text-accent-text hover:underline"
              >
                {t("portal.usersTitle")}
              </Link>
            </div>
            {!user.mfaEnrolled ? <Note tone="warn">{t("portal.mfaRecommended")}</Note> : null}
          </CardBody>
        </Card>
      </div>

      {/* ── Notifications ────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("profile.notifications")}
          caption={t("profile.notificationsHint")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="640px">
            <thead>
              <tr>
                <TH>{t("common.filter")}</TH>
                <TH width="112px" align="center">
                  {t("profile.inApp")}
                </TH>
                <TH width="112px" align="center">
                  {t("profile.email")}
                </TH>
                <TH width="130px" align="end" />
              </tr>
            </thead>
            <tbody>
              {prefs.map((p) => (
                <TR key={p.id}>
                  <TD>
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="text-ui text-ink">{ar ? p.labelAr : p.label}</span>
                      <span className="text-meta leading-snug text-ink-3">
                        {ar ? p.detailAr : p.detail}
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
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-meta font-medium text-med-ink">
                        <IconLock className="size-3.5 shrink-0" />
                        {t("profile.lockedPref")}
                      </span>
                    ) : null}
                  </TD>
                </TR>
              ))}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {/* ── Report recipients ────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("portal.reportRecipients")}
          caption={t("portal.reportRecipientsHint")}
          dense
          trailing={
            <Button size="sm" variant="subtle">
              <IconPlus className="size-4" />
              {t("templates.addRecipient")}
            </Button>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="720px">
            <thead>
              <tr>
                <TH width="210px">{t("templates.reportType")}</TH>
                <TH>{t("templates.cc")}</TH>
                <TH width="170px" className="hidden md:table-cell">
                  {t("common.updated")}
                </TH>
                <TH width="104px" align="end" />
              </tr>
            </thead>
            <tbody>
              {REPORT_TYPES.map((rt) => {
                const list = lists.find((c) => c.reportType === rt);
                return (
                  <TR key={rt}>
                    <TD>
                      <span className="text-ui text-ink">{t(`templates.reportTypes.${rt}`)}</span>
                    </TD>
                    <TD>
                      {list?.cc.length ? (
                        <ul className="flex flex-wrap gap-x-3 gap-y-1">
                          {list.cc.map((addr) => (
                            <li key={addr} className="flex items-center gap-1.5">
                              <IconMail className="size-3.5 shrink-0 text-ink-3" />
                              <span className="ident text-meta text-ink-2">{addr}</span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-body text-muted">{t("templates.noRecipients")}</span>
                      )}
                      {/* BCC is not shown to the tenant. The operator's own
                          archive mailbox is on some of these lists and is
                          not the client's business. */}
                    </TD>
                    <TD className="hidden md:table-cell">
                      {list ? (
                        <DateText className="text-meta text-ink-3">
                          {fmtDate(list.updatedAt, locale)}
                        </DateText>
                      ) : (
                        <span className="text-meta text-muted">—</span>
                      )}
                    </TD>
                    <TD align="end">
                      <Button size="sm" variant="quiet">
                        {t("common.edit")}
                      </Button>
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="border-t border-border-subtle px-5 py-4">
          <div className="flex flex-wrap items-center gap-2">
            <Tag tone="accent">{t("reports.immutable")}</Tag>
            <p className="min-w-0 flex-1 text-body leading-relaxed text-ink-3">
              {t("reports.immutableHint")}
            </p>
          </div>
        </CardBody>
      </Card>

      <Note tone="neutral">{t("common.unsavedHint")}</Note>
    </div>
  );
}
