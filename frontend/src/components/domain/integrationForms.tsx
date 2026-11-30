import type { Locale, T } from "@/i18n";
import type { ApiKey, CcList, Tenant } from "@/lib/types";
import { API_SCOPES, WEBHOOK_EVENTS } from "@/lib/types";
import type { IssuedCredential } from "@/lib/integrationActions";
import {
  CodeBlock,
  FieldLabel,
  Input,
  Note,
  Select,
  Tag,
  Textarea,
} from "@/components/ui/primitives";
import { Context, Panel, Submit } from "@/components/domain/formShell";
import {
  acknowledgeCredentialAction,
  createApiKeyAction,
  createCefTargetAction,
  createWebhookAction,
  revokeApiKeyAction,
  setCcListAction,
} from "@/lib/integrationActions";

/* ─────────────────────────────────────────────────────────────────────────
 * The controls that hand out, withdraw or redirect machine access.
 *
 * Same frame as every other panel in the product — see `formShell.tsx` for
 * the shape and why it is a plain form. What is here is the content of each
 * decision, and three of them carry a consequence the screen has to state
 * rather than imply:
 *
 *  · an issued secret is visible exactly once, so the panel showing it says
 *    so before the reader scrolls past it;
 *  · revoking breaks whatever is using the key, now, with no undo;
 *  · a scope ending in `:write` lets a machine change a client's data, and
 *    is marked differently from one that only reads.
 *
 * Nothing here authorises anything. `integration.manage` and
 * `cc_list.manage` are re-checked on every call (FR-RBAC-02).
 * ───────────────────────────────────────────────────────────────────────── */

/** A tenant chooser, for the two screens that are cross-tenant.
 *
 *  Required, with no "all" option and no default selection beyond the first
 *  row: a key or an endpoint belongs to exactly one client, and that is a
 *  security boundary rather than a grouping. */
function TenantField({
  tenants,
  t,
  locale,
}: {
  tenants: Tenant[];
  t: T;
  locale: Locale;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <FieldLabel hint={t("integrations.tenantHint")}>{t("cases.tenant")}</FieldLabel>
      <Select
        name="tenantId"
        required
        options={tenants.map((tenant) => ({
          value: tenant.id,
          label: locale === "ar" ? tenant.nameAr : tenant.name,
        }))}
      />
    </label>
  );
}

/** A checkbox list. Used for scopes and for events, which are the same
 *  shape of decision: pick from a closed set the server validates by name. */
function CheckList({
  name,
  items,
  label,
  hint,
  warnOn,
}: {
  name: string;
  items: readonly string[];
  label: string;
  hint: string;
  /** Marks the entries that let a machine change something rather than read
   *  it, so the difference is visible at the moment of choosing. */
  warnOn?: (value: string) => boolean;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="contents">
        <FieldLabel hint={hint}>{label}</FieldLabel>
      </legend>
      <div className="grid grid-cols-1 gap-x-4 gap-y-1.5 sm:grid-cols-2">
        {items.map((value) => (
          <label key={value} className="flex items-center gap-2">
            <input type="checkbox" name={name} value={value} className="accent-accent" />
            <Tag mono tone={warnOn?.(value) ? "warn" : "neutral"}>
              {value}
            </Tag>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

const WRITES = (value: string) => value.endsWith(":write") || value.endsWith(":manage");

/* ── API keys ─────────────────────────────────────────────────────────── */

/** Mint a key (FR-API-03, FR-API-04). */
export function NewApiKeyPanel({
  tenants,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenants: Tenant[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("integrations.newKey")}
      hint={t("integrations.newKeyHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={createApiKeyAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("integrations.keyLabelHint")}>
              {t("integrations.keyLabel")}
            </FieldLabel>
            <Input name="label" required maxLength={120} />
          </label>
          <TenantField tenants={tenants} t={t} locale={locale} />
        </div>

        <CheckList
          name="scopes"
          items={API_SCOPES}
          label={t("integrations.scopes")}
          hint={t("integrations.scopesHint")}
          warnOn={WRITES}
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("integrations.expiryHint")}>
              {t("common.expires")}
            </FieldLabel>
            <Input name="expiresAt" type="date" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("integrations.rateLimitFieldHint")}>
              {t("integrations.rateLimit")}
            </FieldLabel>
            <Input name="rateLimitPerMin" inputMode="numeric" mono placeholder="120" />
          </label>
        </div>

        <Note tone="accent">{t("integrations.shownOnceWarning")}</Note>
        <Submit label={t("integrations.issueKey")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/** Revoke a key. A panel rather than a row button: this takes effect on the
 *  next request and there is nothing to undo it with. */
export function RevokeKeyPanel({
  apiKey,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  apiKey: ApiKey;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("integrations.revokeKey")}
      hint={apiKey.label}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={revokeApiKeyAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="keyId" value={apiKey.id} />

        <dl className="flex flex-col rounded-sm border border-border bg-sunken px-3 py-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-1">
            <dt className="label">{t("integrations.keyPrefix")}</dt>
            <dd className="ident text-body text-ink-2" dir="ltr">
              {apiKey.prefix}…
            </dd>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-1">
            <dt className="label">{t("integrations.scopes")}</dt>
            <dd className="flex flex-wrap justify-end gap-1">
              {apiKey.scopes.map((scope) => (
                <Tag key={scope} mono tone={WRITES(scope) ? "warn" : "neutral"}>
                  {scope}
                </Tag>
              ))}
            </dd>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 py-1">
            <dt className="label">{t("common.lastUsed")}</dt>
            <dd className="text-body text-ink-2">
              {apiKey.lastUsedAt ? apiKey.lastUsedAt.slice(0, 10) : t("common.never")}
            </dd>
          </div>
        </dl>

        <Note tone="bad">{t("integrations.revokeWarning")}</Note>
        <Submit
          label={t("integrations.revokeKey")}
          t={t}
          closeHref={closeHref}
          variant="danger"
        />
      </form>
    </Panel>
  );
}

/* ── Webhooks ─────────────────────────────────────────────────────────── */

/** Register an endpoint (FR-API-05). */
export function NewWebhookPanel({
  tenants,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  tenants: Tenant[];
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("integrations.newEndpoint")}
      hint={t("integrations.newEndpointHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={createWebhookAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,220px)]">
          <label className="flex flex-col gap-1.5">
            <FieldLabel hint={t("integrations.urlHint")}>
              {t("integrations.endpoint")}
            </FieldLabel>
            {/* `type="url"` so a phone offers the right keyboard. HTTPS is
                enforced by the server, which refuses with its reason rather
                than this layer keeping a second copy of the rule. */}
            <Input name="url" type="url" required placeholder="https://" />
          </label>
          <TenantField tenants={tenants} t={t} locale={locale} />
        </div>

        <CheckList
          name="events"
          items={WEBHOOK_EVENTS}
          label={t("integrations.events")}
          hint={t("integrations.eventsHint")}
        />

        <Note tone="accent">{t("integrations.shownOnceWarning")}</Note>
        <Submit label={t("integrations.createEndpoint")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── The one sight of a secret ────────────────────────────────────────── */

/**
 * A credential, shown once.
 *
 * Reached by a redirect rather than rendered in place, and read from an
 * httpOnly cookie rather than from the query string, because a query string
 * is written to browser history, to the next request's referrer and to
 * every proxy log in between.
 *
 * The acknowledge button is the only way out that clears the cookie, but
 * navigating away loses the secret just as completely — the server kept a
 * keyed hash and cannot produce it again. The panel says that rather than
 * letting the reader discover it.
 */
export function IssuedCredentialPanel({
  issued,
  t,
  locale,
  back,
}: {
  issued: IssuedCredential;
  t: T;
  locale: Locale;
  back: string;
}) {
  const isKey = issued.kind === "apiKey";

  return (
    <Panel
      title={isKey ? t("integrations.keyIssued") : t("integrations.endpointCreated")}
      hint={issued.label}
      closeHref={back}
      t={t}
    >
      <Note tone="warn">{t("integrations.copyNow")}</Note>

      <CodeBlock label={isKey ? t("integrations.keySecret") : t("integrations.signingSecret")}>
        {issued.secret}
      </CodeBlock>

      {issued.signatureHeader ? (
        <div className="flex flex-col gap-2">
          <p className="text-body leading-relaxed text-ink-2">
            {t("integrations.verifyHint")}
          </p>
          <CodeBlock label={t("integrations.headers")}>
            {`${issued.signatureHeader}: sha256=<hex digest>
${issued.timestampHeader}: <unix seconds>

signed material: <timestamp>.<raw request body>
algorithm:       HMAC-SHA256`}
          </CodeBlock>
        </div>
      ) : null}

      <form action={acknowledgeCredentialAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <Submit label={t("integrations.savedIt")} t={t} closeHref={back} />
      </form>
    </Panel>
  );
}

/* ── SIEM forwarding ──────────────────────────────────────────────────── */

/** Add a CEF target for one tenant (FR-API-06). */
export function CefTargetPanel({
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
      title={t("integrations.newCefTarget")}
      hint={t("integrations.cefHint")}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={createCefTargetAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={tenantId} />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-[minmax(0,1fr)_120px_150px]">
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("integrations.collectorHost")}</FieldLabel>
            <Input name="host" required maxLength={255} placeholder="siem.example.com" />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("integrations.port")}</FieldLabel>
            <Input name="port" inputMode="numeric" mono value="514" required />
          </label>
          <label className="flex flex-col gap-1.5">
            <FieldLabel>{t("integrations.protocol")}</FieldLabel>
            <Select
              name="protocol"
              value="tls"
              options={[
                { value: "tls", label: "TLS" },
                { value: "tcp", label: "TCP" },
                { value: "udp", label: "UDP" },
              ]}
            />
          </label>
        </div>

        <label className="flex items-baseline gap-2">
          <input
            type="checkbox"
            name="isActive"
            value="1"
            defaultChecked
            className="accent-accent"
          />
          <span className="text-ui text-ink">{t("integrations.forwardNow")}</span>
        </label>

        {/* Offered, and warned about: plenty of collectors speak only UDP,
            and refusing would mean this gets configured somewhere this
            product cannot see it. */}
        <Note tone="warn">{t("integrations.udpWarning")}</Note>
        <Submit label={t("integrations.addTarget")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}

/* ── Report distribution ──────────────────────────────────────────────── */

/**
 * Who is copied on one tenant's reports of one type (FR-COM-08).
 *
 * One textarea per list rather than a repeating field, because these are
 * pasted from an email thread or a handover document. Commas, semicolons
 * and newlines all separate, and the action refuses an entry that is not an
 * address — a trailing comma that became a recipient fails silently at send
 * time, a month later, to a client who did not get their report.
 */
export function CcListPanel({
  list,
  tenantName,
  t,
  locale,
  back,
  closeHref,
  error,
}: {
  list: CcList;
  tenantName: string;
  t: T;
  locale: Locale;
  back: string;
  closeHref: string;
  error?: string;
}) {
  return (
    <Panel
      title={t("templates.editRecipients")}
      hint={`${tenantName} · ${t(`templates.reportTypes.${list.reportType}`)}`}
      closeHref={closeHref}
      t={t}
      error={error}
    >
      <form action={setCcListAction} className="flex flex-col gap-4">
        <Context locale={locale} back={back} />
        <input type="hidden" name="tenantId" value={list.tenantId} />
        <input type="hidden" name="reportType" value={list.reportType} />

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("templates.ccHint")}>{t("templates.cc")}</FieldLabel>
          <Textarea name="cc" rows={3} value={list.cc.join("\n")} />
        </label>

        <label className="flex flex-col gap-1.5">
          <FieldLabel hint={t("templates.bccHint")}>{t("templates.bcc")}</FieldLabel>
          <Textarea name="bcc" rows={2} value={list.bcc.join("\n")} />
        </label>

        <Note tone="neutral">{t("templates.recipientsNote")}</Note>
        <Submit label={t("common.save")} t={t} closeHref={closeHref} />
      </form>
    </Panel>
  );
}
