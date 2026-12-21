import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import { can, listApiKeys, listTenants } from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { fmtDate, fmtNum, lri, relative } from "@/lib/format";
import { API_SCOPES } from "@/lib/types";
import { issuedCredentialOnce } from "@/lib/integrationActions";
import { ActionLink } from "@/components/domain/formShell";
import {
  IssuedCredentialPanel,
  NewApiKeyPanel,
  RevokeKeyPanel,
} from "@/components/domain/integrationForms";
import {
  Card,
  CardBody,
  CardHead,
  Chevron,
  cn,
  CodeBlock,
  DateText,
  Note,
  Num,
  SectionHead,
  StatusPill,
  Tag,
  TD,
  TH,
  TR,
  TableWrap,
  TenantMark,
} from "@/components/ui/primitives";
import { IconKey, IconPlus } from "@/components/chrome/icons";

/* API keys (FR-API-03/04).
 *
 * Two decisions on this screen are the interesting ones:
 *
 *   · Revoked and expired keys stay listed, greyed rather than removed. A
 *     key that vanishes from the interface takes its audit trail with it,
 *     and "which key was that integration using in June?" is a question
 *     somebody asks after an incident, not before.
 *   · Only the prefix is ever shown. The secret appears once at creation
 *     and is not retrievable, so the screen says that rather than offering
 *     a reveal control that would have to be refused.
 *
 * Keys are scoped to one tenant. That is a security boundary, not a
 * grouping convenience — isolation is enforced by row-level security
 * server-side against the key's tenant, and the scope column shows what a
 * key can do within it.
 */

const STATUS_TONE = { active: "ok", revoked: "bad", expired: "idle" } as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function ApiKeysPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* `?act=` names the open panel and `?id=` the key it concerns;
     `?error=&m=&mAr=` carries a refusal back from the action that produced
     it. URL state rather than client state, so a half-finished decision is
     linkable, survives a reload and works with scripting off. */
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

  /* The endpoints behind this screen each call `require('integration.manage')` and
     refuse regardless of what is rendered — this only decides whether the
     viewer gets the screen or a sentence saying their role does not include
     it. Without it they would get a page of failed reads. */
  if (!(await can("integration.manage"))) {
    return <NotPermitted capability="integration.manage" locale={locale} t={t} />;
  }

  const ar = locale === "ar";

  const keys = await listApiKeys();
  const tenants = await listTenants();
  const active = keys.filter((k) => k.status === "active");

  const back = `/${locale}/console/integrations/api-keys`;
  const panel = query.act ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));

  /* Read only while the panel that shows it is open. It is one sight of a
     secret the server cannot reproduce, and reading it on every render of
     this screen would be a cookie lookup that does nothing. */
  const issued = panel === "issued" ? await issuedCredentialOnce() : null;
  const revoking =
    panel === "revoke-key" ? keys.find((k) => k.id === query.id) : undefined;

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link
          href={`/${locale}/console/integrations`}
          className="hover:text-ink hover:underline"
        >
          {t("integrations.title")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("integrations.keysTitle")}</span>
      </nav>

      <SectionHead
        title={t("integrations.keysTitle")}
        caption={t("integrations.keysSubtitle")}
        trailing={
          <ActionLink href={`${back}?act=new-key`} variant="primary">
            <IconPlus className="size-4" />
            {t("integrations.newKey")}
          </ActionLink>
        }
      />

      {/* The open panel, above the table it acts on, so a refusal lands in
          one predictable place whichever control produced it. */}
      {panel === "new-key" ? (
        <NewApiKeyPanel
          tenants={tenants}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {revoking ? (
        <RevokeKeyPanel
          apiKey={revoking}
          t={t}
          locale={locale}
          back={back}
          closeHref={back}
          error={error}
        />
      ) : null}
      {issued ? (
        <IssuedCredentialPanel issued={issued} t={t} locale={locale} back={back} />
      ) : null}
      {error && !panel ? <Note tone="bad">{error}</Note> : null}

      <Card>
        <CardHead
          title={t("integrations.keysTitle")}
          dense
          trailing={
            <span className="flex items-center gap-2 text-meta text-ink-3">
              <Num>
                {fmtNum(active.length, locale)} / {fmtNum(keys.length, locale)}
              </Num>
              {t("common.enabled").toLowerCase()}
            </span>
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1120px">
            <thead>
              <tr>
                <TH>{t("integrations.keyLabel")}</TH>
                <TH width="134px">{t("cases.tenant")}</TH>
                <TH width="180px">{t("integrations.keyPrefix")}</TH>
                <TH width="250px" className="hidden lg:table-cell">
                  {t("integrations.scopes")}
                </TH>
                <TH width="170px">{t("integrations.rateLimit")}</TH>
                <TH width="150px" className="hidden md:table-cell">
                  {t("common.lastUsed")}
                </TH>
                <TH width="104px" align="end" srLabel={t("common.actions")} />
              </tr>
            </thead>
            <tbody>
              {keys.map((k) => {
                const tenant = tenants.find((x) => x.id === k.tenantId)!;
                const inactive = k.status !== "active";
                return (
                  <TR key={k.id}>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-1">
                        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                          <IconKey
                            className={cn(
                              "size-4 shrink-0",
                              inactive ? "text-muted" : "text-ink-3",
                            )}
                          />
                          <span
                            className={cn(
                              "min-w-0 truncate text-ui",
                              inactive ? "text-muted line-through" : "font-medium text-ink",
                            )}
                          >
                            {k.label}
                          </span>
                        </span>
                        <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-meta text-ink-3">
                          <StatusPill
                            tone={STATUS_TONE[k.status]}
                            label={
                              k.status === "active"
                                ? t("common.enabled")
                                : k.status === "revoked"
                                  ? t("common.revoked")
                                  : t("common.expired")
                            }
                          />
                          <span>
                            {t("common.createdBy")} {k.createdBy} ·{" "}
                            <DateText>{fmtDate(k.createdAt, locale)}</DateText>
                          </span>
                        </span>
                      </span>
                    </TD>
                    <TD>
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD>
                      {/* Prefix plus an elision, never a reveal control. */}
                      <span className="ident text-meta text-ink-2" dir="ltr">
                        {k.prefix}
                        <span className="text-muted">{"…"}</span>
                      </span>
                    </TD>
                    <TD className="hidden lg:table-cell">
                      <span className="flex flex-wrap gap-1">
                        {k.scopes.map((s) => (
                          <Tag key={s} mono tone={s.endsWith(":write") ? "warn" : "neutral"}>
                            {s}
                          </Tag>
                        ))}
                      </span>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <Num className="text-body text-ink-2">
                          {fmtNum(k.rateLimitPerMin, locale)} {t("integrations.perMinute")}
                        </Num>
                        <Num className="text-meta text-ink-3">
                          {t("integrations.usedLastHour")}: {fmtNum(k.usedLastHour, locale)}
                        </Num>
                      </span>
                    </TD>
                    <TD className="hidden md:table-cell">
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <span className="text-body text-ink-2">
                          {k.lastUsedAt ? relative(k.lastUsedAt, t) : t("common.never")}
                        </span>
                        {k.expiresAt ? (
                          <span
                            className={cn(
                              "text-meta",
                              k.status === "expired" ? "text-med-ink" : "text-ink-3",
                            )}
                          >
                            {t("common.expires")}{" "}
                            <DateText>{fmtDate(k.expiresAt, locale)}</DateText>
                          </span>
                        ) : (
                          <span className="text-meta text-muted">{t("common.never")}</span>
                        )}
                      </span>
                    </TD>
                    <TD align="end">
                      {k.status === "active" ? (
                        <ActionLink
                          href={`${back}?act=revoke-key&id=${encodeURIComponent(k.id)}`}
                          variant="danger"
                        >
                          {t("integrations.revokeKey")}
                        </ActionLink>
                      ) : (
                        <span className="text-meta text-muted">—</span>
                      )}
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
        <CardBody className="flex flex-col gap-3 border-t border-border-subtle px-5 py-4">
          <Note tone="accent">{t("integrations.keyPrefixHint")}</Note>
          <Note tone="neutral">{t("integrations.revokedNote")}</Note>
        </CardBody>
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("integrations.scopes")} dense />
          <CardBody className="px-5 py-4">
            <ul className="flex flex-col gap-2">
              {API_SCOPES.map((s) => (
                <li key={s} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Tag mono tone={s.endsWith(":write") || s.endsWith(":manage") ? "warn" : "neutral"}>
                    {s}
                  </Tag>
                  <span className="min-w-0 flex-1 text-body text-ink-3">
                    {s.endsWith(":write") || s.endsWith(":manage")
                      ? ar
                        ? "يكتب — يتطلّب مراجعة قبل الإصدار"
                        : "Writes — review before issuing"
                      : ar
                        ? "قراءة فقط"
                        : "Read only"}
                  </span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("integrations.rateLimit")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-2">
              {t("integrations.rateLimitHint")}
            </p>
            {/* The headers a client should read, since the alternative is an
                integrator writing a fixed sleep and hoping. */}
            <CodeBlock label={lri("HTTP 429")}>
              {`HTTP/1.1 429 Too Many Requests
RateLimit-Limit: 120
RateLimit-Remaining: 0
RateLimit-Reset: 37
Retry-After: 37`}
            </CodeBlock>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
