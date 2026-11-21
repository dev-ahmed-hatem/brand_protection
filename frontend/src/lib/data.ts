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
import { OPEN_STATES, SEVERITY_ORDER } from "./types";
import type { Case, CaseState, Severity } from "./types";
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
