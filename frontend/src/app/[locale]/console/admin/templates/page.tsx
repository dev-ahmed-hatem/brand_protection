import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listCcLists, listReportTemplates, listTenants } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { ActionLink } from "@/components/domain/formShell";
import { CcListPanel } from "@/components/domain/integrationForms";
import { fmtDate, lri } from "@/lib/format";
import {
  Button,
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  DateText,
  Note,
  SectionHead,
  StatusPill,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
  Toggle,
} from "@/components/ui/primitives";
import { IconLock, IconMail, IconPlus, IconTemplate } from "@/components/chrome/icons";

/* Report templates (FR-ADM-04) and distribution lists (FR-ADM-05, FR-COM-04).
 *
 * The versioning behaviour is the part worth demonstrating. `tpl-monthly`
 * is published at 4.2 and assigned to three tenants; `tpl-monthly-v5` is
 * the same template as an unassigned draft. Publishing it does not rewrite
 * the reports already issued from 4.2 — an issued report records the
 * template version that produced it, and a correction is a new report
 * version rather than an edit. That is why a draft cannot be assigned.
 *
 * Two sections are locked on every template and say so: the cover (period
 * and scope) and the integrity statement (hash provenance). A report that
 * cannot state its own period or where its hashes came from is not
 * evidence, so neither is a per-template choice.
 *
 * The Saafi row in the distribution table has no recipients at all. It is
 * shown as an empty state rather than silently defaulting to the primary
 * contact, because a silent default is exactly how a report reaches the
 * wrong inbox.
 */

const REPORT_TYPES = ["monthly", "quarterly", "incident", "takedown_update"] as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function TemplatesPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* `?act=cc&id=<tenant>:<reportType>` names the distribution list being
     edited — a composite because that pair is the row's identity and the
     list itself may not exist yet as a row of its own. */
  searchParams: Promise<{
    act?: string;
    id?: string;
    error?: string;
    m?: string;
    mAr?: string;
  }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();
  const t = makeT(locale);
  const query = await searchParams;

  /* The endpoints behind this screen each call `require('report_template.edit')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("report_template.edit"))) {
    return <NotPermitted capability="report_template.edit" locale={locale} t={t} />;
  }

  const ar = locale === "ar";

  const templates = await listReportTemplates();
  const ccLists = await listCcLists();
  const tenants = await listTenants();

  const back = `/${locale}/console/admin/templates`;
  const panel = query.act ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));
  const editing =
    panel === "cc"
      ? ccLists.find((c) => `${c.tenantId}:${c.reportType}` === query.id)
      : undefined;
  const editingTenant = editing
    ? tenants.find((x) => x.id === editing.tenantId)
    : undefined;

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/admin`} className="hover:text-ink hover:underline">
          {t("admin.tenantsTitle")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("templates.title")}</span>
      </nav>

      <SectionHead
        title={t("templates.title")}
        caption={t("templates.subtitle")}
        trailing={
          <Button variant="primary" size="sm">
            <IconPlus className="size-4" />
            {t("templates.newTemplate")}
          </Button>
        }
      />

      {editing && editingTenant ? (
        <CcListPanel
          list={editing}
          tenantName={ar ? editingTenant.nameAr : editingTenant.name}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      {/* ── Templates ───────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {templates.map((tpl) => {
          const assigned = tpl.assignedTo
            .map((id) => tenants.find((x) => x.id === id))
            .filter((x): x is NonNullable<typeof x> => Boolean(x));
          const isDraft = tpl.status === "draft";

          return (
            <Card key={tpl.id}>
              <CardHead
                dense
                title={
                  <span className="flex min-w-0 items-center gap-2">
                    <IconTemplate className="size-[18px] shrink-0 text-ink-3" />
                    <span className="min-w-0 truncate">{ar ? tpl.nameAr : tpl.name}</span>
                    <span className="num shrink-0 rounded-xs border border-border bg-sunken px-1 py-px text-micro font-semibold text-ink-2">
                      v{tpl.version}
                    </span>
                  </span>
                }
                trailing={
                  <StatusPill
                    tone={isDraft ? "idle" : "ok"}
                    label={isDraft ? t("reports.draft") : t("reports.issued")}
                  />
                }
              />
              <CardBody className="flex flex-col gap-4 px-5 py-4">
                <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                  <span className="flex items-center gap-1.5">
                    <span className="label">{t("reports.mode")}:</span>
                    <span className="text-body text-ink-2">
                      {t(`templates.modes.${tpl.mode}`)}
                    </span>
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="label">{t("templates.languages")}:</span>
                    <span className="flex gap-1">
                      {tpl.languages.map((l) => (
                        <Tag key={l} mono>
                          {l}
                        </Tag>
                      ))}
                    </span>
                  </span>
                </div>

                {/* Sections. Two are locked on every template. */}
                <div className="flex flex-col gap-1.5">
                  <span className="label">{t("templates.sections")}</span>
                  <ul className="flex flex-col">
                    {tpl.sections.map((sec) => (
                      <li
                        key={sec.id}
                        className="flex items-center gap-2.5 border-b border-border-subtle py-2 last:border-0"
                      >
                        <span
                          className={cn(
                            "min-w-0 flex-1 truncate text-body",
                            sec.included ? "text-ink" : "text-muted",
                          )}
                        >
                          {ar ? sec.labelAr : sec.label}
                        </span>
                        {sec.locked ? (
                          <span
                            className="flex shrink-0 items-center gap-1.5 text-meta font-medium text-med-ink"
                            title={lri(t("templates.sectionsHint"))}
                          >
                            <IconLock className="size-3.5" />
                            {t("common.required")}
                          </span>
                        ) : (
                          <Toggle
                            on={sec.included}
                            label={`${ar ? sec.labelAr : sec.label}`}
                          />
                        )}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="flex flex-col gap-1.5">
                  <span className="label">{t("templates.assignedTo")}</span>
                  {assigned.length ? (
                    <ul className="flex flex-wrap gap-2">
                      {assigned.map((x) => (
                        <li key={x.id} className="flex items-center gap-1.5">
                          <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                          <span className="text-body text-ink-2">{x.shortName}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <span className="text-body text-muted">{t("templates.unassigned")}</span>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-border-subtle pt-3">
                  <span className="text-meta text-ink-3">
                    {t("common.updatedBy")} {tpl.updatedBy} ·{" "}
                    <DateText>{fmtDate(tpl.updatedAt, locale)}</DateText>
                  </span>
                  <span className="flex gap-1.5">
                    <Button size="sm" variant="quiet">
                      {t("templates.preview")}
                    </Button>
                    {isDraft ? (
                      <Button size="sm" variant="primary">
                        {t("templates.publish")}
                      </Button>
                    ) : (
                      <Button size="sm">{t("common.edit")}</Button>
                    )}
                  </span>
                </div>

                {isDraft ? <Note tone="warn">{t("templates.draftNote")}</Note> : null}
              </CardBody>
            </Card>
          );
        })}
      </div>

      <Note tone="accent">{t("templates.previewHint")}</Note>
      <Note tone="neutral">{t("templates.sectionsHint")}</Note>

      {/* ── Distribution lists ──────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("templates.distribution")}
          caption={t("templates.distributionSubtitle")}
          dense
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1000px">
            <thead>
              <tr>
                <TH width="150px">{t("cases.tenant")}</TH>
                <TH width="190px">{t("templates.reportType")}</TH>
                <TH>{t("templates.cc")}</TH>
                <TH width="250px" className="hidden lg:table-cell">
                  {t("templates.bcc")}
                </TH>
                <TH width="104px" align="end" />
              </tr>
            </thead>
            <tbody>
              {tenants.flatMap((tenant) =>
                REPORT_TYPES.map((rt) => {
                  const list = ccLists.find(
                    (c) => c.tenantId === tenant.id && c.reportType === rt,
                  );
                  /* Only render a row where a list exists, plus the one
                     tenant that has a row with nothing in it — an empty row
                     per unconfigured combination would be 16 rows of noise. */
                  if (!list) return null;
                  const empty = list.cc.length === 0 && list.bcc.length === 0;

                  return (
                    <TR key={`${tenant.id}-${rt}`}>
                      <TD>
                        <span className="flex items-center gap-1.5">
                          <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                          <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
                        </span>
                      </TD>
                      <TD>
                        <span className="text-body text-ink">
                          {t(`templates.reportTypes.${rt}`)}
                        </span>
                      </TD>
                      <TD>
                        {empty ? (
                          <span className="flex min-w-0 flex-col gap-0.5">
                            <span className="text-body font-medium text-med-ink">
                              {t("templates.noRecipients")}
                            </span>
                            <span className="text-meta leading-snug text-ink-3">
                              {t("templates.noRecipientsHint")}
                            </span>
                          </span>
                        ) : (
                          <ul className="flex flex-wrap gap-x-3 gap-y-1">
                            {list.cc.map((addr) => (
                              <li key={addr} className="flex items-center gap-1.5">
                                <IconMail className="size-3.5 shrink-0 text-ink-3" />
                                <span className="ident text-meta text-ink-2">{addr}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </TD>
                      <TD className="hidden lg:table-cell">
                        {list.bcc.length ? (
                          <ul className="flex flex-col gap-1">
                            {list.bcc.map((addr) => (
                              <li key={addr} className="ident truncate text-meta text-ink-3">
                                {addr}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <span className="text-meta text-muted">{t("common.none")}</span>
                        )}
                      </TD>
                      <TD align="end">
                        <ActionLink
                          href={`${back}?act=cc&id=${encodeURIComponent(`${tenant.id}:${rt}`)}`}
                        >
                          {empty ? t("templates.addRecipient") : t("common.edit")}
                        </ActionLink>
                      </TD>
                    </TR>
                  );
                }),
              )}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="border-t border-border-subtle px-5 py-4">
          <Note tone="warn">{t("templates.noRecipientsHint")}</Note>
        </CardBody>
      </Card>
    </div>
  );
}
