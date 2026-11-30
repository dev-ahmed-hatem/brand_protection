import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale, makeT } from "@/i18n";
import { NotPermitted } from "@/components/chrome/guard";
import {
  can,
  listTenants,
  listWebhookDeliveries,
  listWebhookEndpoints,
} from "@/lib/data";
import { errorMessage } from "@/lib/formResult";
import { fmtDate, fmtDateTime, fmtNum, lri, relative } from "@/lib/format";
import { WEBHOOK_EVENTS } from "@/lib/types";
import { issuedCredentialOnce, setWebhookStatusAction, retryDeliveriesAction } from "@/lib/integrationActions";
import { ActionButton, ActionLink } from "@/components/domain/formShell";
import {
  IssuedCredentialPanel,
  NewWebhookPanel,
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
import { IconPlus } from "@/components/chrome/icons";

/* Outbound webhooks (FR-API-05) and the delivery log.
 *
 * The endpoint worth looking at in a demo is Al-Masar's: seven consecutive
 * failures, marked `failing`, with the delivery log showing attempt 4 of 6
 * still retrying and two older events that exhausted their attempts. That
 * is the whole argument for having a delivery log at all — the alternative
 * is a tenant reporting missing tickets a week later with nothing on either
 * side to reconstruct from.
 *
 * The signature section says to verify the timestamp as well as the HMAC,
 * because a signature alone does not prevent replay and an integrator who
 * only checks the digest has built something that accepts a captured
 * payload indefinitely.
 */

const STATUS_TONE = { active: "ok", paused: "idle", failing: "bad" } as const;
const OUTCOME_TONE = { delivered: "ok", retrying: "warn", failed: "bad" } as const;

/* Per-viewer and per-tenant: this reads the session cookie, so it is never
   prerendered. Blocking rather than streamed, because a half-rendered
   security screen invites a decision from incomplete information. */
export const instant = false;

export default async function WebhooksPage({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string }>;
  /* `?act=` names the open panel; `?error=&m=&mAr=` carries a refusal back
     from the action that produced it. URL state rather than client state,
     the same as everywhere else in this product. */
  searchParams: Promise<{
    act?: string;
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

  const endpoints = await listWebhookEndpoints();
  const deliveries = await listWebhookDeliveries();
  const tenants = await listTenants();
  const endpointOf = (id: string) => endpoints.find((e) => e.id === id)!;

  const back = `/${locale}/console/integrations/webhooks`;
  const panel = query.act ?? "";
  const error = errorMessage(locale, query, t("actions.failed"));

  /* Read only while the panel that shows it is open: one sight of a signing
     secret the server keeps encrypted and will not hand back. */
  const issued = panel === "issued" ? await issuedCredentialOnce() : null;

  return (
    <div className="flex flex-col gap-5">
      <nav className="flex items-center gap-1.5 text-body text-ink-3">
        <Link href={`/${locale}/console/integrations`} className="hover:text-ink hover:underline">
          {t("integrations.title")}
        </Link>
        <Chevron size={11} />
        <span className="text-ink-2">{t("integrations.webhooksTitle")}</span>
      </nav>

      <SectionHead
        title={t("integrations.webhooksTitle")}
        caption={t("integrations.webhooksSubtitle")}
        trailing={
          <ActionLink href={`${back}?act=new-endpoint`} variant="primary">
            <IconPlus className="size-4" />
            {t("integrations.newEndpoint")}
          </ActionLink>
        }
      />

      {panel === "new-endpoint" ? (
        <NewWebhookPanel
          tenants={tenants}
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

      {/* ── Endpoints ────────────────────────────────────────────────── */}
      <Card>
        <CardHead title={t("integrations.endpoint")} dense />
        <CardBody pad={false}>
          <ul className="flex flex-col">
            {endpoints.map((e) => {
              const tenant = tenants.find((x) => x.id === e.tenantId)!;
              return (
                <li
                  key={e.id}
                  className="grid grid-cols-1 gap-x-6 gap-y-3 border-b border-border-subtle px-5 py-4 last:border-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,260px)]"
                >
                  <div className="flex min-w-0 flex-col gap-2">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="text-body text-ink-2">{tenant.shortName}</span>
                      </span>
                      <StatusPill
                        tone={STATUS_TONE[e.status]}
                        label={
                          e.status === "active"
                            ? t("common.enabled")
                            : e.status === "paused"
                              /* The state, not the verb. `common.pause`
                                 is the button; reachable only now that the
                                 button works, the pill read "Pause". */
                              ? t("common.paused")
                              : t("integrations.outcomes.failed")
                        }
                      />
                    </div>

                    {/* The destination is the tenant's own system, so unlike
                        an abusive host it is safe to show in full — but it
                        is still not a link: nothing on an operator screen
                        should make an outbound request on a click. */}
                    <span className="ident break-all text-ui text-ink" dir="ltr">
                      {e.url}
                    </span>

                    <div className="flex flex-wrap gap-1">
                      {e.events.map((ev) => (
                        <Tag key={ev} mono>
                          {ev}
                        </Tag>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-meta text-ink-3">
                      <span>
                        {t("integrations.signingSecret")}:{" "}
                        <span className="ident text-ink-2" dir="ltr">
                          {e.secretPrefix}…
                        </span>
                      </span>
                      <span>
                        {t("common.created")} <DateText>{fmtDate(e.createdAt, locale)}</DateText>
                      </span>
                      {e.lastDeliveryAt ? (
                        <span>
                          {t("integrations.deliveryLog")}: {relative(e.lastDeliveryAt, t)}
                        </span>
                      ) : null}
                    </div>

                    {e.status === "failing" ? (
                      <Note tone="warn">{t("integrations.failingEndpoint")}</Note>
                    ) : null}
                  </div>

                  <div className="flex min-w-0 flex-col justify-between gap-3">
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
                      <div className="flex min-w-0 flex-col gap-0.5">
                        <dt className="label truncate">{t("integrations.delivered24h")}</dt>
                        <dd className="text-subhead font-medium leading-none text-ok-ink">
                          <Num>{fmtNum(e.delivered24h, locale)}</Num>
                        </dd>
                      </div>
                      <div className="flex min-w-0 flex-col gap-0.5">
                        <dt className="label truncate">{t("integrations.failed24h")}</dt>
                        <dd
                          className={cn(
                            "text-subhead font-medium leading-none",
                            e.failed24h ? "text-crit-ink" : "text-ink-3",
                          )}
                        >
                          <Num>{fmtNum(e.failed24h, locale)}</Num>
                        </dd>
                      </div>
                    </dl>
                    {e.consecutiveFailures ? (
                      <Num className="text-meta font-medium text-crit-ink">
                        {t("operations.consecutiveFailures")}:{" "}
                        {fmtNum(e.consecutiveFailures, locale)}
                      </Num>
                    ) : null}
                    {/* The only per-endpoint write there is. Replaying is
                        a sweep across every endpoint, so it sits over the
                        delivery log instead of in a row — see the note
                        there.

                        `failing` resumes rather than pauses: the marker
                        means the receiver was refusing, and the act after
                        fixing it is to put the endpoint back, which clears
                        the consecutive-failure count server-side. */}
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                      <ActionButton
                        action={setWebhookStatusAction}
                        fields={{
                          endpointId: e.id,
                          status: e.status === "active" ? "paused" : "active",
                        }}
                        locale={locale}
                        back={back}
                        label={
                          e.status === "active"
                            ? t("integrations.pauseEndpoint")
                            : t("integrations.resumeEndpoint")
                        }
                        variant={e.status === "active" ? "quiet" : "subtle"}
                      />
                      {e.status === "active" ? null : (
                        <span className="text-meta leading-snug text-ink-3">
                          {t("integrations.resumeHint")}
                        </span>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </CardBody>
        <CardBody className="border-t border-border-subtle px-5 py-4">
          {/* There was a "Test" button here. There is no endpoint behind it
              and there should not be: a synthetic ping proves the receiver
              answers, not that a real delivery is signed, routed and
              accepted. The delivery log is the evidence. */}
          <Note tone="neutral">{t("integrations.noTestEndpoint")}</Note>
        </CardBody>
      </Card>

      {/* ── Delivery log ─────────────────────────────────────────────── */}
      <Card>
        <CardHead
          title={t("integrations.deliveryLog")}
          caption={t("integrations.retryDueHint")}
          dense
          trailing={
            <ActionButton
              action={retryDeliveriesAction}
              fields={{}}
              locale={locale}
              back={back}
              label={t("integrations.retryDue")}
              variant="subtle"
            />
          }
        />
        <CardBody pad={false} className="px-2 py-2">
          <TableWrap minWidth="1040px">
            <thead>
              <tr>
                <TH width="150px">{t("caseDetail.when")}</TH>
                <TH width="210px">{t("integrations.events")}</TH>
                <TH width="150px" className="hidden md:table-cell">
                  {t("integrations.endpoint")}
                </TH>
                <TH width="104px" align="end">
                  {t("integrations.attempt")}
                </TH>
                <TH width="128px">{t("integrations.httpStatus")}</TH>
                <TH>{t("integrations.outcome")}</TH>
              </tr>
            </thead>
            <tbody>
              {deliveries.map((d) => {
                const endpoint = endpointOf(d.endpointId);
                const tenant = tenants.find((x) => x.id === endpoint.tenantId)!;
                return (
                  <TR key={d.id}>
                    <TD>
                      <DateText className="text-meta text-ink-2">
                        {fmtDateTime(d.at, locale)}
                      </DateText>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <Tag mono>{d.event}</Tag>
                        <span className="ident truncate text-meta text-ink-3">{d.objectId}</span>
                      </span>
                    </TD>
                    <TD className="hidden md:table-cell">
                      <span className="flex items-center gap-1.5">
                        <TenantMark mark={tenant.mark} accent={tenant.accent} size="sm" />
                        <span className="truncate text-body text-ink-2">{tenant.shortName}</span>
                      </span>
                    </TD>
                    <TD align="end">
                      {/* One <Num> for the whole ratio. */}
                      <Num
                        className={cn(
                          "text-body",
                          d.attempt > 1 ? "font-medium text-med-ink" : "text-ink-2",
                        )}
                      >
                        {fmtNum(d.attempt, locale)} / {fmtNum(d.maxAttempts, locale)}
                      </Num>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-0.5">
                        <Num
                          className={cn(
                            "text-body font-medium",
                            d.httpStatus && d.httpStatus < 300 ? "text-ok-ink" : "text-crit-ink",
                          )}
                        >
                          {d.httpStatus ?? "—"}
                        </Num>
                        {d.latencyMs ? (
                          <Num className="text-meta text-ink-3">
                            {fmtNum(d.latencyMs, locale)} ms
                          </Num>
                        ) : null}
                      </span>
                    </TD>
                    <TD>
                      <span className="flex min-w-0 flex-col gap-1">
                        <StatusPill
                          tone={OUTCOME_TONE[d.outcome]}
                          label={t(`integrations.outcomes.${d.outcome}`)}
                        />
                        {d.error ? (
                          <span className="text-meta leading-snug text-ink-3">
                            {ar ? d.errorAr : d.error}
                          </span>
                        ) : null}
                        {d.nextRetryAt ? (
                          <span className="text-meta text-med-ink">
                            {t("integrations.nextRetry")}{" "}
                            <DateText>{fmtDateTime(d.nextRetryAt, locale)}</DateText>
                          </span>
                        ) : null}
                      </span>
                    </TD>
                  </TR>
                );
              })}
            </tbody>
          </TableWrap>
        </CardBody>
      </Card>

      {/* ── Signature and events reference ──────────────────────────── */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <CardHead title={t("integrations.signingSecret")} dense />
          <CardBody className="flex flex-col gap-3 px-5 py-4">
            <p className="text-body leading-relaxed text-ink-2">{t("integrations.signingHint")}</p>
            <CodeBlock label={lri("POST")}>
              {`POST /hooks/brand-protection HTTP/1.1
Content-Type: application/json
X-Sentinel-Event: case.state_changed
X-Sentinel-Delivery: wd-2
X-Sentinel-Timestamp: 1763714760
X-Sentinel-Signature: sha256=4f1a…c7d2

signature = HMAC-SHA256(secret, timestamp + "." + raw_body)`}
            </CodeBlock>
          </CardBody>
        </Card>

        <Card>
          <CardHead title={t("integrations.events")} dense />
          <CardBody className="px-5 py-4">
            <ul className="flex flex-wrap gap-1.5">
              {WEBHOOK_EVENTS.map((ev) => (
                <li key={ev}>
                  <Tag mono>{ev}</Tag>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-body leading-relaxed text-ink-3">
              {t("integrations.siemHint")}
            </p>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
