import { ALL_CASES } from "./mock/cases";
import {
  AMBIGUOUS_REPLIES,
  ESCALATIONS,
  QUOTAS,
  REPORTS,
  SCAN_RUNS,
  DISCOVERED_ASSETS,
} from "./mock/ops";
import { PORTAL_TENANT_ID, TENANTS } from "./mock/tenants";
import {
  ALL_USERS,
  MFA_DEVICES,
  NOTIFICATIONS,
  OPERATOR_NOTIFY_PREFS,
  OPERATOR_USERS,
  SESSIONS,
  TENANT_NOTIFY_PREFS,
  TENANT_USERS,
} from "./mock/people";
import {
  API_KEYS,
  CC_LISTS,
  EXPORT_JOBS,
  INTEGRATIONS,
  PLATFORM_SETTINGS,
  PLAYBOOKS,
  REPORT_TEMPLATES,
  SUPPRESSIONS,
  TENANT_QUEUES,
  WEBHOOK_DELIVERIES,
  WEBHOOK_ENDPOINTS,
} from "./mock/platform";
import { AUDIT_ENTRIES, INTEGRITY_RUN } from "./mock/audit";
import { OPEN_STATES, SEVERITY_ORDER } from "./types";
import type {
  ApiKey,
  AuditEntry,
  Case,
  CaseState,
  CcList,
  ExportJob,
  Integration,
  MfaDevice,
  NotificationPreference,
  PlatformSettings,
  PlatformUser,
  ProviderPlaybook,
  ReportTemplate,
  Role,
  Severity,
  SuppressionEntry,
  TenantQueue,
  UserSession,
  WebhookEndpoint,
} from "./types";
import { ageDays } from "./format";

/* ─────────────────────────────────────────────────────────────────────────
 * Data access seam.
 *
 * Every screen reads through these functions and never imports a fixture
 * directly. When the Django/django-ninja API lands, each function here
 * becomes a fetch against /api/v1/ (wrapped in TanStack Query on the client)
 * and no screen changes. Filtering and sorting semantics defined here are
 * the contract the API must satisfy.
 *
 * Tenant scoping note: in production, isolation is enforced server-side by
 * PostgreSQL row-level security (FR-TEN-03). The `tenantId` argument below
 * narrows a view; it is NOT the security control and never should be.
 * ───────────────────────────────────────────────────────────────────────── */

export interface CaseFilters {
  tenantId?: string;
  severities?: Severity[];
  states?: CaseState[];
  /** Free text across identifier, reference and abuse type. */
  q?: string;
  openOnly?: boolean;
  sort?: "severity" | "age" | "lastSeen";
  limit?: number;
}

const sevRank = (s: Severity) => SEVERITY_ORDER.indexOf(s);

export function listCases(filters: CaseFilters = {}): Case[] {
  const { tenantId, severities, states, q, openOnly, sort = "severity", limit } = filters;
  let rows = ALL_CASES;

  if (tenantId) rows = rows.filter((c) => c.tenantId === tenantId);
  if (severities?.length) rows = rows.filter((c) => severities.includes(c.severity));
  if (states?.length) rows = rows.filter((c) => states.includes(c.state));
  if (openOnly) rows = rows.filter((c) => OPEN_STATES.includes(c.state));
  if (q) {
    const needle = q.toLowerCase().trim();
    rows = rows.filter(
      (c) =>
        c.identifier.toLowerCase().includes(needle) ||
        c.ref.toLowerCase().includes(needle) ||
        c.abuseType.includes(needle) ||
        (c.punycode?.toLowerCase().includes(needle) ?? false),
    );
  }

  const sorted = [...rows].sort((a, b) => {
    if (sort === "severity") {
      const d = sevRank(a.severity) - sevRank(b.severity);
      if (d !== 0) return d;
      return new Date(b.lastSeen).getTime() - new Date(a.lastSeen).getTime();
    }
    if (sort === "age") {
      return new Date(a.firstDetected).getTime() - new Date(b.firstDetected).getTime();
    }
    return new Date(b.lastSeen).getTime() - new Date(a.lastSeen).getTime();
  });

  return limit ? sorted.slice(0, limit) : sorted;
}

export function getCase(id: string): Case | undefined {
  return ALL_CASES.find((c) => c.id === id || c.ref === id);
}

export function listTenants() {
  return TENANTS;
}

/** Severity histogram over open cases — drives the dashboard distribution. */
export function severityMix(tenantId?: string): Array<{ severity: Severity; count: number }> {
  const rows = listCases({ tenantId, openOnly: true });
  return SEVERITY_ORDER.map((severity) => ({
    severity,
    count: rows.filter((c) => c.severity === severity).length,
  }));
}

export function caseCounts(tenantId?: string) {
  const all = listCases({ tenantId });
  const open = all.filter((c) => OPEN_STATES.includes(c.state));
  const removed = all.filter((c) => c.state === "resolved_removed");
  const removedThisMonth = removed.filter(
    (c) => new Date(c.lastSeen) >= new Date("2026-11-01T00:00:00Z"),
  );
  return {
    total: all.length,
    open: open.length,
    critical: open.filter((c) => c.severity === "critical").length,
    high: open.filter((c) => c.severity === "high").length,
    removed: removed.length,
    removedThisMonth: removedThisMonth.length,
    falsePositives: all.filter((c) => c.state === "closed_false_positive").length,
    pendingApproval: open.filter((c) => c.state === "pending_approval").length,
  };
}

/** Median days from first submission to confirmed removal. */
export function medianTimeToRemoval(tenantId?: string): number {
  const days = listCases({ tenantId })
    .filter((c) => c.state === "resolved_removed" && c.takedown?.daysOpen != null)
    .map((c) => c.takedown!.daysOpen!)
    .sort((a, b) => a - b);
  if (!days.length) return 0;
  const mid = Math.floor(days.length / 2);
  return days.length % 2 ? days[mid] : Math.round((days[mid - 1] + days[mid]) / 2);
}

/* ── Review queue (FR-CASE-10) ───────────────────────────────────────── */

export function reviewQueue(tenantId?: string) {
  const scope = (t: string) => !tenantId || t === tenantId;

  const escalations = ESCALATIONS.filter((e) => scope(e.tenantId));
  const approvals = listCases({ tenantId, states: ["pending_approval"] });
  const rejected = listCases({ tenantId }).filter(
    (c) => c.takedown?.state === "rejected" || c.state === "resolved_rejected",
  );
  const ambiguous = AMBIGUOUS_REPLIES.filter((r) => scope(r.tenantId));
  const stale = listCases({ tenantId, openOnly: true }).filter(
    (c) => ageDays(c.lastSeen) > 7 && !["pending_approval", "submitted", "under_review"].includes(c.state),
  );

  return {
    escalations,
    approvals,
    rejected,
    ambiguous,
    stale,
    total: escalations.length + approvals.length + rejected.length + ambiguous.length + stale.length,
  };
}

/* ── Takedowns ───────────────────────────────────────────────────────── */

export function listTakedowns(tenantId?: string) {
  return listCases({ tenantId })
    .filter((c) => c.takedown)
    .map((c) => ({ case: c, takedown: c.takedown! }))
    .sort((a, b) => sevRank(a.case.severity) - sevRank(b.case.severity));
}

export function takedownPipeline(tenantId?: string) {
  const rows = listTakedowns(tenantId);
  const stages: Array<{ state: string; count: number }> = [
    "drafted",
    "pending_approval",
    "submitted",
    "under_review",
    "removed",
    "rejected",
  ].map((state) => ({ state, count: rows.filter((r) => r.takedown.state === state).length }));
  return stages;
}

/* ── Ops, reports, assets, quotas ────────────────────────────────────── */

export function listScanRuns(tenantId?: string) {
  return tenantId ? SCAN_RUNS.filter((r) => r.tenantId === tenantId) : SCAN_RUNS;
}

export function listReports(tenantId?: string) {
  const rows = tenantId ? REPORTS.filter((r) => r.tenantId === tenantId) : REPORTS;
  return [...rows].sort(
    (a, b) => new Date(b.generatedAt).getTime() - new Date(a.generatedAt).getTime(),
  );
}

export function listDiscoveredAssets(tenantId: string) {
  return DISCOVERED_ASSETS.filter((a) => a.tenantId === tenantId);
}

export function getQuotas(tenantId: string) {
  return QUOTAS[tenantId] ?? [];
}

/* ── Portal scoping ──────────────────────────────────────────────────── */

/** The portal is hard-scoped to one tenant. It never accepts a tenant id
 *  from the URL, so no portal screen can be pointed at another tenant. */
export const portalTenantId = PORTAL_TENANT_ID;

export function portalCases(filters: Omit<CaseFilters, "tenantId"> = {}) {
  return listCases({ ...filters, tenantId: PORTAL_TENANT_ID });
}

/** The portal never shows internal comments or agent audit internals
 *  (FR-POR-07). Stripping happens here so no screen can leak by omission. */
export function portalCase(id: string): Case | undefined {
  const found = getCase(id);
  if (!found || found.tenantId !== PORTAL_TENANT_ID) return undefined;
  return {
    ...found,
    comments: found.comments.filter((c) => c.visibility === "client_visible"),
    agentRuns: [],
    takedown: found.takedown
      ? { ...found.takedown, body: "", bodyAr: "", manifest: [] }
      : undefined,
  };
}

/* ─────────────────────────────────────────────────────────────────────────
 * Identity, platform configuration and integrations.
 *
 * Same seam, same rule: these become `fetch` calls against /api/v1/ and no
 * screen changes. Two notes carried into the real implementation:
 *
 *   · `currentUser()` resolves from the session server-side. It takes no
 *     argument here and must never take one — a user id in a URL is how an
 *     IDOR gets built.
 *   · Role is returned for display only. Every authorisation decision is
 *     made server-side against the authenticated principal (FR-RBAC-02);
 *     hiding a control in this layer is never the control.
 * ───────────────────────────────────────────────────────────────────────── */

/** The signed-in operator. */
export function currentUser(): PlatformUser {
  return OPERATOR_USERS.find((u) => u.id === "u-layla")!;
}

/** The signed-in portal user. Scoped to `portalTenantId` by construction. */
export function currentPortalUser(): PlatformUser {
  return TENANT_USERS.find((u) => u.id === "u-hessa")!;
}

export interface UserFilters {
  scope?: "operator" | "tenant";
  tenantId?: string;
  roles?: Role[];
  statuses?: Array<PlatformUser["status"]>;
  q?: string;
}

export function listUsers(filters: UserFilters = {}): PlatformUser[] {
  const { scope, tenantId, roles, statuses, q } = filters;
  let rows = ALL_USERS;
  if (scope) rows = rows.filter((u) => u.scope === scope);
  if (tenantId) rows = rows.filter((u) => u.tenantId === tenantId);
  if (roles?.length) rows = rows.filter((u) => roles.includes(u.role));
  if (statuses?.length) rows = rows.filter((u) => statuses.includes(u.status));
  if (q) {
    const needle = q.toLowerCase().trim();
    rows = rows.filter(
      (u) =>
        u.name.toLowerCase().includes(needle) ||
        u.email.toLowerCase().includes(needle) ||
        u.nameAr.includes(needle),
    );
  }
  return rows;
}

export function getUser(id: string): PlatformUser | undefined {
  return ALL_USERS.find((u) => u.id === id);
}

/** Sessions for one user. Current session first — it is the one the reader
 *  is sitting in, and the one they must not be offered a revoke button for. */
export function listSessions(userId: string): UserSession[] {
  return SESSIONS.filter((s) => s.userId === userId).sort(
    (a, b) => Number(b.current) - Number(a.current),
  );
}

export function listMfaDevices(userId: string): MfaDevice[] {
  return MFA_DEVICES.filter((d) => d.userId === userId).sort(
    (a, b) => Number(b.primary) - Number(a.primary),
  );
}

export function listNotifications(opts: { unreadOnly?: boolean; limit?: number } = {}) {
  let rows = [...NOTIFICATIONS].sort(
    (a, b) => new Date(b.at).getTime() - new Date(a.at).getTime(),
  );
  if (opts.unreadOnly) rows = rows.filter((n) => !n.read);
  return opts.limit ? rows.slice(0, opts.limit) : rows;
}

export function unreadNotificationCount(): number {
  return NOTIFICATIONS.filter((n) => !n.read).length;
}

export function notifyPrefs(scope: "operator" | "tenant"): NotificationPreference[] {
  return scope === "operator" ? OPERATOR_NOTIFY_PREFS : TENANT_NOTIFY_PREFS;
}

/* ── Integrations ────────────────────────────────────────────────────── */

export function listIntegrations(): Integration[] {
  return INTEGRATIONS;
}

export function getIntegration(id: string): Integration | undefined {
  return INTEGRATIONS.find((i) => i.id === id);
}

/** Counts by status, for the header strip. `not_configured` is counted
 *  separately from `unavailable` on purpose: an M3 connector nobody has set
 *  up is not an outage. */
export function integrationHealth() {
  const by = (s: Integration["status"]) => INTEGRATIONS.filter((i) => i.status === s).length;
  return {
    total: INTEGRATIONS.length,
    available: by("available"),
    degraded: by("degraded"),
    unavailable: by("unavailable"),
    notConfigured: by("not_configured"),
    retries24h: INTEGRATIONS.reduce((s, i) => s + i.retries24h, 0),
  };
}

export function listApiKeys(tenantId?: string): ApiKey[] {
  const rows = tenantId ? API_KEYS.filter((k) => k.tenantId === tenantId) : API_KEYS;
  // Active first, then by creation date: a revoked key stays visible but
  // never at the top.
  return [...rows].sort(
    (a, b) =>
      Number(b.status === "active") - Number(a.status === "active") ||
      new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
  );
}

export function listWebhookEndpoints(tenantId?: string): WebhookEndpoint[] {
  return tenantId ? WEBHOOK_ENDPOINTS.filter((w) => w.tenantId === tenantId) : WEBHOOK_ENDPOINTS;
}

export function getWebhookEndpoint(id: string): WebhookEndpoint | undefined {
  return WEBHOOK_ENDPOINTS.find((w) => w.id === id);
}

export function listWebhookDeliveries(opts: { endpointId?: string; tenantId?: string } = {}) {
  let rows = WEBHOOK_DELIVERIES;
  if (opts.endpointId) rows = rows.filter((d) => d.endpointId === opts.endpointId);
  if (opts.tenantId) {
    const ids = new Set(listWebhookEndpoints(opts.tenantId).map((w) => w.id));
    rows = rows.filter((d) => ids.has(d.endpointId));
  }
  return [...rows].sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime());
}

/* ── Operations ──────────────────────────────────────────────────────── */

export function listTenantQueues(): TenantQueue[] {
  // Largest share first: the tenant consuming the most worker time is the
  // one a fair-scheduling question is usually about.
  return [...TENANT_QUEUES].sort((a, b) => b.sharePct - a.sharePct);
}

export function listExportJobs(tenantId?: string): ExportJob[] {
  const rows = tenantId ? EXPORT_JOBS.filter((j) => j.tenantId === tenantId) : EXPORT_JOBS;
  return [...rows].sort(
    (a, b) => new Date(b.requestedAt).getTime() - new Date(a.requestedAt).getTime(),
  );
}

export function listSuppressions(tenantId?: string): SuppressionEntry[] {
  const rows = tenantId ? SUPPRESSIONS.filter((s) => s.tenantId === tenantId) : SUPPRESSIONS;
  return [...rows].sort(
    (a, b) => new Date(a.expiresAt).getTime() - new Date(b.expiresAt).getTime(),
  );
}

/* ── Audit (FR-ADM-12) ──────────────────────────────────────────────────
 * Filtering semantics here are the contract the API must satisfy. Note that
 * `tenantId` narrows a view and is not the isolation control: an
 * operator_admin sees their own tenants' records, and row-level security —
 * not this filter — is what enforces that. */

export interface AuditFilters {
  tenantId?: string;
  categories?: Array<AuditEntry["category"]>;
  actorKinds?: Array<AuditEntry["actorKind"]>;
  q?: string;
}

export function listAuditEntries(filters: AuditFilters = {}): AuditEntry[] {
  const { tenantId, categories, actorKinds, q } = filters;
  let rows = AUDIT_ENTRIES;
  if (tenantId) rows = rows.filter((e) => e.tenantId === tenantId);
  if (categories?.length) rows = rows.filter((e) => categories.includes(e.category));
  if (actorKinds?.length) rows = rows.filter((e) => actorKinds.includes(e.actorKind));
  if (q) {
    const needle = q.toLowerCase().trim();
    rows = rows.filter(
      (e) =>
        e.actor.toLowerCase().includes(needle) ||
        e.action.toLowerCase().includes(needle) ||
        e.objectId.toLowerCase().includes(needle) ||
        e.correlationId.toLowerCase().includes(needle),
    );
  }
  return [...rows].sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime());
}

export function integrityRun() {
  return INTEGRITY_RUN;
}

/* ── Templates, distribution lists and playbooks ─────────────────────── */

export function listReportTemplates(): ReportTemplate[] {
  return [...REPORT_TEMPLATES].sort(
    (a, b) =>
      Number(b.status === "published") - Number(a.status === "published") ||
      a.name.localeCompare(b.name, "en"),
  );
}

export function listCcLists(tenantId?: string): CcList[] {
  return tenantId ? CC_LISTS.filter((c) => c.tenantId === tenantId) : CC_LISTS;
}

export function listPlaybooks(): ProviderPlaybook[] {
  return PLAYBOOKS;
}

export function platformSettings(): PlatformSettings {
  return PLATFORM_SETTINGS;
}
