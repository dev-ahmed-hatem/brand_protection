import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listPlaybooks } from "@/lib/data";
import { fmtDate, fmtNum, fmtPct, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  DateText,
  Meter,
  MilestoneTag,
  Note,
  Num,
  SectionHead,
  StatTile,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
} from "@/components/ui/primitives";
import { IconAlert, IconLock, IconMail, IconPlaybook, IconPlus } from "@/components/chrome/icons";

/* Provider playbooks (FR-ADM-11).
 *
 * This is deliberately not a contact list, and the outcome columns are why.
 * The offshore registrar submits 31 requests in ninety days and gets 9
 * removals at a median of 186 hours; the CDN submits 22 and gets 20 at a
 * median of 9. Those two rows argue for different things — the first for a
 * changed escalation path, the second for keeping what works — and neither
 * argument is available from a screen that only records an address.
 *
 * A removal rate below 50% is marked. Not red-flagged as an error, because
 * a hard provider is not a misconfiguration, but marked, because a playbook
 * nobody revisits is how a tenant spends a year of submissions on a
 * provider that was never going to answer.
 *
 * Brand-seed dependency is shown per playbook: submission is blocked at
 * configuration time for a tenant with no stored authorisation, rather than
 * refused at submit time after an analyst has done all the work.
 */

const CHANNEL_ICON = { email: IconMail, api: IconPlaybook, web_form_manual: IconAlert } as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function PlaybooksPage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);

  /* The endpoints behind this screen each call `require('playbook.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("playbook.manage"))) {
    return <NotPermitted capability="playbook.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";

  const playbooks = await listPlaybooks();
  const submitted = playbooks.reduce((s, p) => s + p.submitted90d, 0);
  const removed = playbooks.reduce((s, p) => s + p.removed90d, 0);
  const weakest = playbooks.reduce((worst, p) =>
    p.removed90d / p.submitted90d < worst.removed90d / worst.submitted90d ? p : worst,
  );

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("playbooks.title")}</span>
      </nav>

      <SectionHead
        title={t("playbooks.title")}
        caption={t("playbooks.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            <IconPlus className="size-4" />
            {t("playbooks.newPlaybook")}
          </Button>
        }
      />

      <Card>
        <CardBody className="grid grid-cols-2 gap-x-6 gap-y-6 px-5 py-5 sm:grid-cols-4 sm:gap-x-8">
          <StatTile caption={t("playbooks.submitted")} value={fmtNum(submitted, locale)} />
          <StatTile
            caption={t("playbooks.removed")}
            value={fmtNum(removed, locale)}
            tone="ok"
          />
          <StatTile
            caption={t("playbooks.removalRate")}
            value={fmtPct(removed / submitted, locale)}
          />
          <StatTile
            caption={t("playbooks.needsReview")}
            value={fmtNum(
              playbooks.filter((p) => p.removed90d / p.submitted90d < 0.5).length,
              locale,
            )}
            hint={ar ? weakest.providerAr : weakest.provider}
            tone="crit"
          />
        </CardBody>
      </Card>

      {/* ── Outcomes table ─────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("playbooks.outcomes")}
          caption={t("playbooks.outcomesHint")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1060px">
            <thead>
              <tr>
                <TH>{t("playbooks.provider")}</TH>
                <TH width="150px">{t("caseDetail.channel")}</TH>
                <TH width="104px" align="end">
                  {t("playbooks.submitted")}
                </TH>
                <TH width="104px" align="end">
                  {t("playbooks.removed")}
                </TH>
                <TH width="180px">{t("playbooks.removalRate")}</TH>
                <TH width="128px" align="end">
                  {t("playbooks.medianTime")}
                </TH>
                <TH width="140px" className="hidden lg:table-cell">
                  {t("playbooks.escalateAfter")}
                </TH>
              </tr>
            </thead>
            <tbody>
              {playbooks.map((p) => {
                const rate = p.removed90d / p.submitted90d;
                const weak = rate < 0.5;
                const Channel = CHANNEL_ICON[p.channel];
                return (
                  <TR key={p.id}>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="truncate text-ui font-medium text-ink">
                          {ar ? p.providerAr : p.provider}
                        </span>
                        <span className="truncate text-meta text-ink-3">
                          {t(`playbooks.kinds.${p.kind}`)}
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <Channel className="size-3.5 shrink-0 text-ink-3" />
                        <span className="truncate text-body text-ink-2">
                          {t(`playbooks.channels.${p.channel}`)}
                        </span>
                      </span>
                    </TD>
                    <TD align="end">
                      <Num className="text-body text-ink-2">{fmtNum(p.submitted90d, locale)}</Num>
                    </TD>
                    <TD align="end">
                      <Num className="text-body font-medium text-ink">
                        {fmtNum(p.removed90d, locale)}
                      </Num>
                    </TD>
                    <TD>
                      <span className="flex flex-col gap-1">
                        <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                          <Num
                            className={cn(
                              "text-body font-medium",
                              weak ? "text-crit-ink" : "text-ok-ink",
                            )}
                          >
                            {fmtPct(rate, locale)}
                          </Num>
                          {weak ? <Tag tone="bad">{t("playbooks.needsReview")}</Tag> : null}
                        </span>
                        <Meter
                          value={p.removed90d}
                          max={p.submitted90d}
                          tone={weak ? "crit" : "ok"}
                          label={t("playbooks.removalRate")}
                        />
                      </span>
                    </TD>
                    <TD align="end">
                      <Num
                        className={cn(
                          "text-body",
                          p.medianHours > 120 ? "font-medium text-med-ink" : "text-ink-2",
                        )}
                      >
                        {fmtNum(p.medianHours, locale)}h
                      </Num>
                    </TD>
                    <TD className="hidden lg:table-cell">
                      <Num className="text-body text-ink-2">
                        {fmtNum(p.escalateAfterDays, locale)} {ar ? "يوم" : "days"}
                      </Num>
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {/* ── Playbook detail cards ──────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {playbooks.map((p) => {
          const rate = p.removed90d / p.submitted90d;
          const weak = rate < 0.5;
          return (
            <Card key={p.id}>
              <CardHead
                dense
                title={
                  <span className="flex min-w-0 items-center gap-2">
                    <IconPlaybook className="size-[18px] shrink-0 text-ink-3" />
                    <span className="min-w-0 truncate">{ar ? p.providerAr : p.provider}</span>
                  </span>
                }
                trailing={
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Tag>{t(`playbooks.kinds.${p.kind}`)}</Tag>
                    <Tag tone="accent">{t(`playbooks.channels.${p.channel}`)}</Tag>
                    <MilestoneTag milestone="M3" />
                  </div>
                }
              />
              <CardBody className="flex flex-col gap-3.5 px-5 py-4">
                <div className="flex flex-col gap-1">
                  <span className="label">{t("playbooks.destination")}</span>
                  {/* Not a mailto link. Nothing on an operator screen should
                      open a mail client with a provider's abuse desk
                      pre-filled and no case pack attached. */}
                  <span className="ident break-all text-body text-ink-2" dir="ltr">
                    {p.destination}
                  </span>
                </div>

                <div className="flex flex-col gap-1.5">
                  <span className="label">{t("playbooks.appliesTo")}</span>
                  <ul className="flex flex-wrap gap-1.5">
                    {p.appliesTo.map((a) => (
                      <li key={a}>
                        <Tag>{t(`abuse.${a}`)}</Tag>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="flex flex-col gap-1">
                  <span className="label">
                    {t("playbooks.escalationPath")} ·{" "}
                    <Num>
                      {t("playbooks.escalateAfter")} {fmtNum(p.escalateAfterDays, locale)}
                      {ar ? " يوم" : " days"}
                    </Num>
                  </span>
                  <p
                    className={cn(
                      "max-w-[70ch] rounded-e-sm border-s-2 px-2.5 py-1.5 text-body leading-relaxed",
                      weak
                        ? "border-s-crit bg-crit-subtle/60 text-ink-2"
                        : "border-s-border-strong bg-sunken/60 text-ink-2",
                    )}
                  >
                    {ar ? p.escalationPathAr : p.escalationPath}
                  </p>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border-subtle pt-3">
                  <span className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-meta text-ink-3">
                    <span className="flex items-center gap-1.5">
                      <span className="label">{t("playbooks.correspondenceLanguage")}:</span>
                      {p.language === "both" ? t("playbooks.both") : p.language.toUpperCase()}
                    </span>
                    {p.requiresBrandSeed ? (
                      <span
                        className="flex items-center gap-1.5 font-medium text-med-ink"
                        title={lri(t("playbooks.brandSeedHint"))}
                      >
                        <IconLock className="size-3.5 shrink-0" />
                        {t("playbooks.requiresBrandSeed")}
                      </span>
                    ) : null}
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="text-meta text-ink-3">
                      {p.updatedBy} · <DateText>{fmtDate(p.updatedAt, locale)}</DateText>
                    </span>
                    <Button size="sm">{t("common.edit")}</Button>
                  </span>
                </div>
              </CardBody>
            </Card>
          );
        })}
      </div>

      <Note tone="warn">{t("playbooks.brandSeedHint")}</Note>
      <Note tone="neutral">{t("playbooks.outcomesHint")}</Note>
    </div>
  );
}
