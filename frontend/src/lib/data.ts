import { ApiError, get, getOrNull, post, softGet, type Paged } from "./api";
import { OPEN_STATES, SEVERITY_ORDER } from "./types";
import type {
  ApiKey,
  AuditEntry,
  Case,
  CaseState,
  CcList,
  CefTarget,
  DiscoveredAsset,
  Escalation,
  ExportJob,
  InboundReply,
  Integration,
  MfaDevice,
  Notification,
  NotificationPreference,
  PlatformSettings,
  PlatformUser,
  ProviderPlaybook,
  ReportDetail,
  ReportInstance,
  ReportSection,
  TakedownDraft,
  Role,
  ScanCandidate,
  ScanRun,
  ScoreSimulation,
  ScoringRule,
  Severity,
  SuppressionEntry,
  TenantQueue,
  Tenant,
  UserSession,
  WebhookDelivery,
  WebhookEndpoint,
} from "./types";

/* ─────────────────────────────────────────────────────────────────────────
 * Data access seam.
 *
 * Every screen reads through these functions and never calls `fetch` itself.
 * Each one is a request against /api/v1/, and the filtering and sorting
 * semantics are the server's — this file no longer re-implements them, it
 * passes them along. Where a comment below says a rule is enforced
 * server-side, that is load-bearing rather than reassuring: the backend
 * applies it whether or not this file asks.
 *
 * Tenant scoping note: isolation is enforced server-side by PostgreSQL
 * row-level security plus the application-layer scoping behind it
 * (FR-TEN-03). The `tenantId` argument below narrows a view; it is NOT the
 * security control and never should be. Passing another tenant's id does not
 * widen what a portal user can see, because the portal endpoints do not read
 * a tenant id from the request at all.
 *
 * These functions are async. They were synchronous while the data was a
 * fixture; they are requests now, and the screens are already server
 * components, so `await` is the only change a screen needed.
 * ───────────────────────────────────────────────────────────────────────── */

const sevRank = (s: Severity) => SEVERITY_ORDER.indexOf(s);

export interface CaseFilters {
  tenantId?: string;
  severities?: Severity[];
  states?: CaseState[];
  /** Free text across identifier, reference and abuse type. */
  q?: string;
  openOnly?: boolean;
  campaignId?: string;
  sort?: "severity" | "age" | "lastSeen";
  limit?: number;
  offset?: number;
}

function caseQuery(filters: CaseFilters): Record<string, unknown> {
  return {
    tenantId: filters.tenantId,
    severities: filters.severities,
    states: filters.states,
    q: filters.q,
    openOnly: filters.openOnly ? true : undefined,
    campaignId: filters.campaignId,
    sort: filters.sort ?? "severity",
    limit: filters.limit ?? 200,
    offset: filters.offset ?? 0,
  };
}

/* ── Cases and findings ──────────────────────────────────────────────────
 * The sort order, the open-state set and the free-text fields are all
 * applied by the server. They used to be applied here, and the duplication
 * was the point of risk: two implementations of "most severe first" drift,
 * and the one the user sees is not the one the export uses. */

export async function listCases(filters: CaseFilters = {}): Promise<Case[]> {
  const page = await get<Paged<Case>>("/cases", caseQuery(filters));
  return page.items;
}

/** The same query with its total, for a table that shows "N of M". */
export async function pageCases(filters: CaseFilters = {}): Promise<Paged<Case>> {
  return get<Paged<Case>>("/cases", caseQuery(filters));
}

/** One case, by id or by reference. Null when there is no such case. */
export async function getCase(id: string): Promise<Case | undefined> {
  const found = await getOrNull<Case>(`/cases/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

export async function listTenants(): Promise<Tenant[]> {
  return get<Tenant[]>("/tenants");
}

export async function getTenant(tenantId: string): Promise<Tenant | undefined> {
  const found = await getOrNull<Tenant>(`/tenants/${encodeURIComponent(tenantId)}`);
  return found ?? undefined;
}

/** Everything the dashboard renders, in one request.
 *
 * Combined deliberately: five requests for five tiles is five chances for a
 * partial render, and the numbers have to agree with each other. */
export interface Dashboard {
  counts: CaseCounts;
  severityMix: Array<{ severity: Severity; count: number }>;
  medianDaysToRemoval: number;
  takedownPipeline: Array<{ state: string; count: number }>;
  reviewQueueTotal: number;
  capabilities: string[];
}

export async function dashboard(tenantId?: string): Promise<Dashboard> {
  return get<Dashboard>("/cases/dashboard", { tenant: tenantId });
}

export interface CaseCounts {
  total: number;
  open: number;
  critical: number;
  high: number;
  removed: number;
  removedThisMonth: number;
  falsePositives: number;
  pendingApproval: number;
}

/** Severity histogram over open cases — drives the dashboard distribution. */
export async function severityMix(
  tenantId?: string,
): Promise<Array<{ severity: Severity; count: number }>> {
  return (await dashboard(tenantId)).severityMix;
}

export async function caseCounts(tenantId?: string): Promise<CaseCounts> {
  return (await dashboard(tenantId)).counts;
}

/** Median days from first submission to confirmed removal. */
export async function medianTimeToRemoval(tenantId?: string): Promise<number> {
  return (await dashboard(tenantId)).medianDaysToRemoval;
}

/* ── Review queue (FR-CASE-10) ───────────────────────────────────────── */

export interface ReviewQueue {
  escalations: Escalation[];
  approvals: Case[];
  rejected: Array<{
    id: string;
    caseId: string;
    caseRef: string;
    identifier: string;
    provider: string;
    state: string;
    rejectionReason?: string;
    submittedAt: string | null;
  }>;
  ambiguous: InboundReply[];
  stale: Case[];
  total: number;
}

export async function reviewQueue(tenantId?: string): Promise<ReviewQueue> {
  return get<ReviewQueue>("/cases/review-queue", { tenant: tenantId });
}

/* ── Takedowns ───────────────────────────────────────────────────────── */

export interface TakedownRow {
  id: string;
  caseId: string;
  caseRef: string;
  tenantId: string;
  identifier: string;
  severity: Severity;
  caseState: CaseState;
  provider: string;
  providerAr: string;
  playbook: string;
  playbookKind: string;
  destination: string;
  /* The same unions TakedownDraft declares. These are the same
     server fields, so widening them to a bare string here would make
     the two types describe different things. */
  channel: "email" | "api" | "web_form_manual";
  state: TakedownDraft["state"];
  subject: string;
  subjectAr: string;
  body: string;
  bodyAr: string;
  draftedBy: string;
  draftedAt: string;
  approvedBy?: string;
  approvedAt?: string;
  submittedAt?: string;
  resolvedAt?: string;
  daysOpen?: number;
  escalateAfterDays: number;
  escalatedAt?: string;
  sandbox: boolean;
  rejectionReason: string | null;
  manifest: Array<{
    evidenceId: string;
    label: string;
    labelAr: string;
    sha256: string;
    verified: boolean;
  }>;
  /** Computed server-side for the current principal, so the console can
   *  disable the button. The server re-checks on the call (FR-RBAC-02). */
  canApprove: boolean;
  dueForEscalation: boolean;
  fourEyesRequired: boolean;
}

/** A takedown paired with its case, which is how every screen reads it.
 *
 * The endpoint returns one flat row carrying both, because a takedown table
 * shows columns from each and two requests would have to be joined in the
 * client. This splits it back into the pair the screens already expect. */
export interface TakedownPair {
  case: Case;
  takedown: TakedownRow;
}

function toPair(row: TakedownRow & { caseDetail?: Case }): TakedownPair {
  /* The case fields the row carries, shaped as a Case for the table. The
   * server sends the handful a takedown row actually displays rather than
   * the whole composite, so the rest are filled with their empty values. */
  const kase = {
    id: row.caseId,
    ref: row.caseRef,
    tenantId: row.tenantId,
    identifier: row.identifier,
    severity: row.severity,
    state: row.caseState,
  } as Case;

  return { case: kase, takedown: row };
}

export async function listTakedowns(tenantId?: string): Promise<TakedownPair[]> {
  const page = await get<{ total: number; items: TakedownRow[] }>("/takedowns", {
    tenant: tenantId,
    limit: 400,
  });
  // Most severe first, matching the case list's ordering.
  return page.items
    .map(toPair)
    .sort((a, b) => sevRank(a.case.severity) - sevRank(b.case.severity));
}

export async function getTakedown(id: string): Promise<TakedownRow | undefined> {
  const found = await getOrNull<TakedownRow>(`/takedowns/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

export async function takedownPipeline(
  tenantId?: string,
): Promise<Array<{ state: string; count: number }>> {
  return get<Array<{ state: string; count: number }>>("/takedowns/pipeline", {
    tenant: tenantId,
  });
}

/* ── Ops, reports, assets, quotas ────────────────────────────────────── */

export async function listScanRuns(tenantId?: string): Promise<ScanRun[]> {
  return get<ScanRun[]>("/detection/scans", { tenant: tenantId, limit: 60 });
}

/** One scan run, by id.
 *
 * This is what makes the outcome of a manual scan a link rather than
 * something a screen has to remember. The trigger redirects carrying the run
 * id; the page reads the run back, freshly, and renders what it actually did.
 * Returns undefined for an id that no longer resolves, so a stale link shows
 * an empty result rather than a crash. */
export async function getScanRun(runId: string): Promise<ScanRun | undefined> {
  const found = await getOrNull<ScanRun>(
    `/detection/scans/${encodeURIComponent(runId)}`,
  );
  return found ?? undefined;
}

/** What one run looked at, rejections included.
 *
 * `rejectedOnly` is the usual way round: on a permutation sweep nearly every
 * candidate is rejected, and the stored reason is the answer to "why did we
 * not raise this?". The total is of the whole set either way, so a filtered
 * read still says how much it is a slice of. */
export async function scanCandidates(
  runId: string,
  options: { rejectedOnly?: boolean; limit?: number } = {},
): Promise<{ total: number; items: ScanCandidate[] }> {
  return get<{ total: number; items: ScanCandidate[] }>(
    `/detection/scans/${encodeURIComponent(runId)}/candidates`,
    { rejected_only: options.rejectedOnly, limit: options.limit },
  );
}

export async function listReports(tenantId?: string): Promise<ReportInstance[]> {
  return get<ReportInstance[]>("/reports", { tenant: tenantId });
}

/** One report, with its artefacts and every earlier version of the same name.
 *
 * A separate read from `listReports` because the artefact hashes and byte
 * sizes are what a download is chosen from, and the version history is the
 * evidence that a correction was a new version rather than an edit
 * (AC-M1-07). Neither belongs on forty rows of a table. */
export async function getReport(id: string): Promise<ReportDetail | undefined> {
  const found = await getOrNull<ReportDetail>(`/reports/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

/** The sections a newly created template starts with.
 *
 * Read rather than hard-coded, so the panel that creates a template shows
 * what the server will actually put in it — including which sections are
 * locked, which is the part a new template's author needs to know. */
export async function reportDefaultSections(): Promise<ReportSection[]> {
  return get<ReportSection[]>("/reports/templates/default-sections");
}

/** The path a report artefact is downloaded from.
 *
 * A plain link to the same-origin API proxy, not a server action: this is a
 * read, it returns a file rather than a page, and `Content-Disposition`
 * on the response is what makes the browser save it. Going through the
 * proxy keeps the session cookie first-party, exactly as every other call
 * from the browser does.
 *
 * The endpoint verifies the artefact against the hash it was issued with
 * before serving a byte of it, so a link that works is also a statement
 * that the file is the one that was issued. */
export function reportDownloadHref(id: string, format: string): string {
  return `/api/v1/reports/${encodeURIComponent(id)}/download/${encodeURIComponent(format)}`;
}

/** The path a captured screenshot is displayed from.
 *
 * A plain `<img src>` to the same-origin API proxy, for the same reasons as
 * the report link above: it is a read, it returns bytes, and going through the
 * proxy keeps the session cookie first-party.
 *
 * Only screenshot artefacts are served this way, and only when their stored
 * content type is an image type — the endpoint refuses anything else rather
 * than downgrading it. That is not FR-CAP-06 being relaxed: the rule forbids
 * rendering captured *markup*, because markup executes, and a PNG does not.
 * DOM, headers, HAR and the rest still arrive as inert attachments.
 *
 * The hash is verified before a byte is served, so an image that loads is also
 * a statement that it is the artefact that was captured. */
export function evidenceImageHref(id: string): string {
  return `/api/v1/evidence/${encodeURIComponent(id)}/image`;
}

/** The same, for a findings export (FR-FDB-04). The link is time-limited
 *  server-side; `downloadable` on the job says whether it still works. */
export function exportDownloadHref(id: string): string {
  return `/api/v1/reports/exports/${encodeURIComponent(id)}/download`;
}

export async function listDiscoveredAssets(tenantId: string): Promise<DiscoveredAsset[]> {
  return get<DiscoveredAsset[]>("/assets/discovered", { tenant: tenantId });
}

export interface MonitoredAsset {
  id: string;
  tenantId: string;
  label: string;
  labelAr: string;
  assetType: string;
  value: string;
  normalisedValue: string;
  cadenceOverride: string;
  /** Resolved server-side through the four-tier order in FR-SCH-02, with the
   *  source named so a screen can say *why* an asset scans when it does. */
  effectiveCadence: string;
  cadenceSource: string;
  severityFloor: string;
  isActive: boolean;
  createdAt: string;
  createdBy: string | null;
}

export async function listAssets(tenantId: string): Promise<MonitoredAsset[]> {
  return get<MonitoredAsset[]>("/assets", { tenant: tenantId });
}

/** Per-platform social coverage, as this deployment is actually configured.
 *
 *  FR-SOC-08. Three facts per platform, and the third is the useful one: can
 *  it be searched, can a named handle be looked up, and which environment
 *  variable is missing when neither. "Social monitoring is unavailable" is not
 *  an actionable sentence; "set YOUTUBE_API_KEY" is. */
export interface SocialCapability {
  search: boolean;
  lookup: boolean;
  covered: boolean;
  sources: string[];
  missing: string[];
}

export interface SocialCapabilities {
  provider: string;
  synthetic: boolean;
  platforms: Record<string, SocialCapability>;
}

export async function socialCapabilities(): Promise<SocialCapabilities> {
  return get<SocialCapabilities>("/detection/social/capabilities");
}

/** Just the platform names a sweep could actually reach, in a stable order.
 *
 *  Sorted rather than left in the server's dictionary order, so the picker does
 *  not reorder itself when a credential is added. */
export async function socialPlatforms(): Promise<string[]> {
  const matrix = await socialCapabilities();
  return Object.entries(matrix.platforms)
    .filter(([, entry]) => entry.covered)
    .map(([platform]) => platform)
    .sort();
}

export interface QuotaRow {
  key: "domains" | "handles" | "takedowns" | "interval";
  packageValue: string;
  effectiveValue: string;
  usage?: number | null;
  usageOf?: number | null;
  overridden: boolean;
  history: Array<{
    at: string;
    by: string;
    from: string;
    to: string;
    reason: string;
    reasonAr: string;
  }>;
}

export async function getQuotas(tenantId: string): Promise<QuotaRow[]> {
  return get<QuotaRow[]>(`/tenants/${encodeURIComponent(tenantId)}/quotas`);
}

/* ── Portal scoping ──────────────────────────────────────────────────────
 * The portal is hard-scoped to one tenant *by the server*. It never accepts
 * a tenant id from the request, so no portal screen can be pointed at
 * another tenant — not because this file declines to pass one, but because
 * the endpoint does not read one. */

export async function portalTenant(): Promise<Tenant | null> {
  const me = await currentPrincipal();
  return me.tenant ?? null;
}

/** The signed-in portal user's own tenant id.
 *
 * Resolved from the session, which is why it is a call rather than the
 * constant it used to be. It exists for screens that need the id to label
 * something — not to scope a request, because the portal endpoints take no
 * tenant id at all.
 */
export async function portalTenantId(): Promise<string> {
  const tenant = await portalTenant();
  if (!tenant) {
    throw new Error(
      "No tenant on the signed-in principal. The portal is for tenant users; " +
        "an operator should use the console.",
    );
  }
  return tenant.id;
}

export async function portalCases(
  filters: Omit<CaseFilters, "tenantId"> = {},
): Promise<Case[]> {
  const page = await get<Paged<Case>>("/portal/cases", caseQuery(filters));
  return page.items;
}

export async function portalPageCases(
  filters: Omit<CaseFilters, "tenantId"> = {},
): Promise<Paged<Case>> {
  return get<Paged<Case>>("/portal/cases", caseQuery(filters));
}

/** One case for the portal.
 *
 * Internal comments, agent runs and the takedown body are stripped by the
 * server in one place (FR-POR-07), so no screen can leak by omission. */
export async function portalCase(id: string): Promise<Case | undefined> {
  const found = await getOrNull<Case>(`/portal/cases/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

export async function portalDashboard(): Promise<Omit<Dashboard, "reviewQueueTotal">> {
  return get<Omit<Dashboard, "reviewQueueTotal">>("/portal/dashboard");
}

/** The client's monitored assets and their discovered inventory.
 *
 * Two lists, not one. A monitored asset is something the client asked us to
 * watch; a discovered host is something we found and are asking them to
 * confirm (AC-M2-05). Merging them would make "needs your attention"
 * impossible to count without separating them again. */
export interface PortalAssets {
  monitored: Array<Omit<MonitoredAsset, "effectiveCadence" | "cadenceSource" | "severityFloor" | "cadenceOverride" | "createdAt" | "createdBy"> & {
    cadence: string;
  }>;
  discovered: DiscoveredAsset[];
}

export async function portalAssets(): Promise<PortalAssets> {
  return get<PortalAssets>("/portal/assets");
}

export async function portalReports(): Promise<ReportInstance[]> {
  return get<ReportInstance[]>("/reports/portal/list");
}

/* ─────────────────────────────────────────────────────────────────────────
 * Identity, platform configuration and integrations.
 *
 * Two notes carried over from when this was a fixture layer, and both are
 * now properties of the server rather than of this file:
 *
 *   · `currentUser()` resolves from the session server-side. It takes no
 *     argument here and must never take one — a user id in a URL is how an
 *     IDOR gets built.
 *   · Role and capabilities are returned for display only. Every
 *     authorisation decision is made server-side against the authenticated
 *     principal (FR-RBAC-02); hiding a control in this layer is never the
 *     control.
 * ───────────────────────────────────────────────────────────────────────── */

export interface Principal {
  user: PlatformUser;
  capabilities: string[];
  tenant: Tenant | null;
  unreadNotifications: number;
  /** The codes themselves are shown once at enrolment and stored only as
   *  keyed hashes, so a count is the most a security screen can honestly
   *  offer. */
  recoveryCodesRemaining: number;
  /** The second-factor policy as it lands on THIS account. All four parts
   *  are needed to draw one row honestly, and the server is the only thing
   *  that knows them. */
  mfa: MfaState;
}

export interface MfaState {
  /** Whether this deployment offers a second factor at all.
   *
   *  A different question from `required`, which is a floor among people
   *  who could have one. False means nobody is challenged and nobody may
   *  enrol — including somebody who already holds a device, whose standing
   *  opt-in is suspended rather than deleted. Off for this phase; see
   *  `settings.MFA_ENABLED`. */
  available: boolean;
  /** Whether a confirmed factor exists. Enrolling IS the opt-in: there is no
   *  separate flag that could drift out of step with the devices. */
  enrolled: boolean;
  /** Whether somebody else compels it. A floor, not the current state. */
  required: boolean;
  /** Which rule compels it, so a locked control can say why rather than
   *  just greying out. `null` means the user decides. */
  enforcedBy: "role" | "deployment" | "tenant" | null;
  /** `enrolled && !required`. Computed on the server so the screen and the
   *  endpoint cannot disagree about who may turn it off. */
  canDisable: boolean;
}

/** Who is signed in, what they may do, and which tenant they belong to. */
export async function currentPrincipal(): Promise<Principal> {
  return get<Principal>("/me");
}

/** The signed-in principal, or null when nobody is signed in.
 *
 * `currentPrincipal` throws on a 401, which is right for every screen behind
 * the session guard: those pages have no sensible rendering for a signed-out
 * visitor and the proxy has already sent them to sign in. The locale root is
 * the one route reachable in both states — it is the public landing page and
 * also the place a signed-in client lands when they type the bare address —
 * so it is the one place that needs to ask without assuming. */
export async function maybePrincipal(): Promise<Principal | null> {
  try {
    /* `/auth/session` rather than `/me`: it is the unauthenticated form of the
       same read, and it answers 401 with the standard envelope rather than a
       redirect this would have to interpret. `/me` would throw the same way,
       but asking a session-gated endpoint whether there is a session is asking
       the wrong door. */
    return await get<Principal>("/auth/session");
  } catch (error) {
    if (error instanceof ApiError && error.isUnauthenticated) return null;
    throw error;
  }
}

/** The signed-in user. */
export async function currentUser(): Promise<PlatformUser> {
  return (await currentPrincipal()).user;
}

/** The signed-in portal user. Scoped to their own tenant by construction. */
export async function currentPortalUser(): Promise<PlatformUser> {
  return currentUser();
}

/** The account part-way through signing in.
 *
 * The second-factor and enrolment screens are reached before a session
 * exists, so `/me` would refuse them. This is the display identity of
 * whoever passed the password step, and it comes back null when there is no
 * sign-in in progress — which is what sends the visitor back to the start
 * rather than showing them a form that cannot succeed. */
export interface PendingUser {
  name: string;
  nameAr: string;
  initials: string;
  email: string;
  mfaEnrolled: boolean;
  methods: string[];
}

export async function pendingUser(): Promise<PendingUser | null> {
  try {
    return await get<PendingUser>("/auth/pending");
  } catch {
    return null;
  }
}

/** Whether the signed-in principal holds a capability.
 *
 * For rendering only — see the note above. */
export async function can(capability: string): Promise<boolean> {
  return (await currentPrincipal()).capabilities.includes(capability);
}

export interface UserFilters {
  scope?: "operator" | "tenant";
  tenantId?: string;
  roles?: Role[];
  statuses?: Array<PlatformUser["status"]>;
  q?: string;
}

export async function listUsers(filters: UserFilters = {}): Promise<PlatformUser[]> {
  return get<PlatformUser[]>("/users", {
    scope: filters.scope,
    tenant: filters.tenantId,
    // The server takes one role and one status; the screens filter by one.
    role: filters.roles?.[0],
    status: filters.statuses?.[0],
    q: filters.q,
  });
}

export async function getUser(id: string): Promise<PlatformUser | undefined> {
  const found = await getOrNull<PlatformUser>(`/users/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

/** Your own sessions. Current session first, and never offered for revocation.
 *
 * Takes no user id, by the same rule as `currentUser`. */
export async function listSessions(): Promise<UserSession[]> {
  return get<UserSession[]>("/me/sessions");
}

/** Another user's sessions, for an administrator. */
export async function listUserSessions(userId: string): Promise<UserSession[]> {
  return get<UserSession[]>(`/users/${encodeURIComponent(userId)}/sessions`);
}

export async function listMfaDevices(): Promise<MfaDevice[]> {
  return get<MfaDevice[]>("/me/mfa-devices");
}

export async function listNotifications(
  opts: { unreadOnly?: boolean; limit?: number } = {},
): Promise<Notification[]> {
  const payload = await get<{ unread: number; items: Notification[] }>("/notifications", {
    unreadOnly: opts.unreadOnly ? true : undefined,
    limit: opts.limit ?? 50,
  });
  return payload.items;
}

export async function unreadNotificationCount(): Promise<number> {
  const payload = await get<{ unread: number }>("/notifications", { limit: 1 });
  return payload.unread;
}

export async function notifyPrefs(): Promise<NotificationPreference[]> {
  return get<NotificationPreference[]>("/me/notification-preferences");
}

/* ── Integrations ────────────────────────────────────────────────────── */

export interface IntegrationHealth {
  total: number;
  available: number;
  degraded: number;
  unavailable: number;
  notConfigured: number;
  retries24h: number;
}

/** One adapter's own account of itself.
 *
 * `synthetic` is true for every mock, and it reaches the screen. A green dot
 * next to a connector that does not exist yet would be the one thing a demo
 * must not do. */
export interface AdapterState {
  slot: string;
  name: string;
  status: string;
  detail: string;
  detailAr: string;
  lastSuccessAt: string | null;
  lastErrorAt: string | null;
  lastError: string | null;
  synthetic: boolean;
  implementation: string;
}

export async function listIntegrations(): Promise<{
  summary: IntegrationHealth;
  items: Integration[];
  adapters: AdapterState[];
}> {
  return get("/integrations");
}

export async function getIntegration(id: string): Promise<Integration | undefined> {
  const found = await getOrNull<Integration>(`/integrations/${encodeURIComponent(id)}`);
  return found ?? undefined;
}

export async function integrationHealth(): Promise<IntegrationHealth> {
  return (await listIntegrations()).summary;
}

export async function listApiKeys(tenantId?: string): Promise<ApiKey[]> {
  return get<ApiKey[]>("/integrations/keys/list", { tenant: tenantId });
}

export async function listWebhookEndpoints(tenantId?: string): Promise<WebhookEndpoint[]> {
  return get<WebhookEndpoint[]>("/integrations/webhooks/list", { tenant: tenantId });
}

export async function getWebhookEndpoint(id: string): Promise<WebhookEndpoint | undefined> {
  const all = await listWebhookEndpoints();
  return all.find((w) => w.id === id);
}

/** SIEM targets for one tenant (FR-API-06).
 *
 *  Takes a tenant id rather than defaulting to all of them: the endpoint is
 *  `/integrations/cef/{tenant_id}` and there is no cross-tenant view of
 *  these, because a collector belongs to a client and the list means
 *  nothing pooled. */
export async function listCefTargets(tenantId: string): Promise<CefTarget[]> {
  return get<CefTarget[]>(`/integrations/cef/${encodeURIComponent(tenantId)}`);
}

export async function listWebhookDeliveries(
  opts: { endpointId?: string; tenantId?: string } = {},
): Promise<WebhookDelivery[]> {
  return get<WebhookDelivery[]>("/integrations/webhooks/deliveries", {
    endpoint: opts.endpointId,
    tenant: opts.tenantId,
  });
}

/* ── Operations ──────────────────────────────────────────────────────── */

export async function listTenantQueues(): Promise<TenantQueue[]> {
  // Largest share first: the tenant consuming the most worker time is the
  // one a fair-scheduling question is usually about. Ordered server-side.
  return get<TenantQueue[]>("/detection/queues");
}

export async function listExportJobs(tenantId?: string): Promise<ExportJob[]> {
  return get<ExportJob[]>("/reports/exports/list", { tenant: tenantId });
}

export async function listSuppressions(tenantId?: string): Promise<SuppressionEntry[]> {
  return get<SuppressionEntry[]>("/assets/suppressions", { tenant: tenantId });
}

export interface FeedCursorRow {
  feed: string;
  position: string | null;
  lastRunAt: string | null;
  lastSuccessAt: string | null;
  consecutiveFailures: number;
  lastError: string | null;
  recordsSeen: number;
}

export async function listFeeds(): Promise<FeedCursorRow[]> {
  return get<FeedCursorRow[]>("/detection/feeds");
}

/* ── Audit (FR-ADM-12) ──────────────────────────────────────────────────
 * Filtering semantics are the server's. `tenantId` narrows a view and is not
 * the isolation control: a super_admin sees everything, an operator_admin
 * sees tenant records, and a client_admin sees only their own tenant's
 * access events — enforced in the one read path, by role. */

export interface AuditFilters {
  tenantId?: string;
  categories?: Array<AuditEntry["category"]>;
  actorKinds?: Array<AuditEntry["actorKind"]>;
  q?: string;
  limit?: number;
}

export async function listAuditEntries(
  filters: AuditFilters = {},
): Promise<AuditEntry[]> {
  return get<AuditEntry[]>("/audit", {
    tenantId: filters.tenantId,
    categories: filters.categories,
    actorKinds: filters.actorKinds,
    q: filters.q,
    limit: filters.limit ?? 200,
  });
}

export interface IntegrityRun {
  id: string;
  ranAt: string;
  nextDueAt: string | null;
  evidenceObjects: number;
  auditRecords: number;
  chains: number;
  mismatches: number;
  signedReportSha: string;
  passed: boolean;
  durationSeconds: number;
  findings: Array<Record<string, unknown>>;
}

export async function integrityRun(): Promise<IntegrityRun | null> {
  return getOrNull<IntegrityRun>("/audit/integrity");
}

/** Everything the platform did on a timer rather than on a decision.
 *
 * Its own read because FR-ESC-06 and FR-AUD-05 both turn on this being
 * visible, and a reviewer asks for this set by name. */
export async function timeoutActions(tenantId?: string): Promise<AuditEntry[]> {
  return get<AuditEntry[]>("/audit/timeout-actions", { tenant: tenantId });
}

/* ── Templates, distribution lists and playbooks ─────────────────────── */

export interface ReportTemplateRow {
  id: string;
  name: string;
  nameAr: string;
  version: string;
  assignedTo: string[];
  mode: string;
  languages: Array<"en" | "ar">;
  sections: ReportSection[];
  updatedBy: string | null;
  updatedAt: string;
  status: "published" | "draft";
  versionCount: number;
}

export async function listReportTemplates(): Promise<ReportTemplateRow[]> {
  // Published first, then by name — ordered server-side.
  return get<ReportTemplateRow[]>("/reports/templates/list");
}

/** The account policy a tenant user is subject to.
 *
 * Narrower than `platformSettings()`, which describes the platform itself
 * and is operator-only: a client sees the part that governs their own
 * account. Served by the portal router, so the tenant comes from the
 * session rather than from the request. */
export interface PortalPolicy {
  session: { absoluteHours: number; idleMinutes: number; invalidateOnRoleChange: boolean };
  mfa: { tenantRequired: boolean; methods: string[] };
  retention: { years: number };
}

export async function portalPolicy(): Promise<PortalPolicy> {
  return get<PortalPolicy>("/portal/policy");
}

/** The session and MFA policy, readable without a session.
 *
 * For the screen that explains why a session ended — which is reached, by
 * definition, without one. Nothing here is a secret; the platform view of
 * settings stays behind `operations.view`. */
export interface SignInPolicy {
  session: { absoluteHours: number; idleMinutes: number; invalidateOnRoleChange: boolean };
  mfa: { operatorRequired: boolean; tenantRequired: boolean; methods: string[] };
}

export async function signInPolicy(): Promise<SignInPolicy> {
  return get<SignInPolicy>("/auth/policy");
}

/** Who receives this tenant's reports, from the portal's own endpoint. */
export async function portalCcLists(): Promise<CcList[]> {
  return get<CcList[]>("/portal/cc-lists");
}

export async function listCcLists(tenantId?: string): Promise<CcList[]> {
  return get<CcList[]>("/notifications/cc-lists", { tenant: tenantId });
}

export async function listPlaybooks(): Promise<ProviderPlaybook[]> {
  return get<ProviderPlaybook[]>("/takedowns/playbooks/list");
}

/**
 * The placeholders a playbook template may contain (FR-ADM-11).
 *
 * Read rather than hard-coded, for the reason the case screen reads
 * `stateOptions` instead of keeping its own copy of the state machine:
 * substitution happens in `render_from_template`, the server refuses a name
 * that module does not fill, and an editor offering one anyway would be
 * offering a typo that reaches a provider verbatim.
 */
export async function templatePlaceholders(): Promise<string[]> {
  const { placeholders } = await get<{ placeholders: string[] }>(
    "/takedowns/playbooks/placeholders",
  );
  return placeholders;
}

/** One case list as the search assistant answered it. */
export interface SearchAnswer {
  question: string;
  /** The constrained filter the model emitted — never SQL. Shown, because
   *  "what did it think I meant" is the question an operator has about any
   *  answer they did not write the filter for themselves. */
  filter: Record<string, unknown>;
  interpretation: string;
  count: number;
  items: Case[];
}

/**
 * Ask the search assistant a question in words (FR-AI-03).
 *
 * A read, despite being a POST, for the same reason as `simulateScore`:
 * nothing is written and the model never touches the database. It emits a
 * constrained filter, the filter is run through the ordinary authorised
 * query path, and the asker therefore sees only what their role and tenant
 * permit (AC-M2-04).
 *
 * Scoped to one client and the server refuses without one, because a filter
 * run across every tenant is the one shape of this feature that could leak
 * between them. The question itself lives in the URL, which is what makes an
 * answer linkable and re-runnable — the same reasoning as `?sim=` on the
 * scoring screen.
 */
export async function askSearch(question: string, tenantId: string): Promise<SearchAnswer> {
  return post<SearchAnswer>("/cases/search", { question }, { tenant: tenantId });
}

export async function listScoringRules(): Promise<ScoringRule[]> {
  return get<ScoringRule[]>("/scoring/rules");
}

/**
 * Score a hypothetical observation against the current rule catalogue.
 *
 * A read, despite being a POST: the engine is asked what it makes of a set
 * of observations and nothing is written. It is a POST because an
 * observation is a record with thirty fields rather than an identifier, and
 * that does not belong in a URL on the wire.
 *
 * The *panel's* state is still the URL, which is what makes a simulation
 * linkable and survives the weight edit it leads to — the screen reads the
 * observation from the query string and posts it from here.
 */
export async function simulateScore(
  observation: Record<string, string | number | boolean>,
): Promise<ScoreSimulation> {
  return post<ScoreSimulation>("/scoring/simulate", observation);
}

/** The score thresholds that map a score to a severity.
 *
 * Served rather than duplicated here: the screen showing the bands has to
 * show the ones the engine applies. */
export interface SeverityBand {
  severity: Severity;
  from: number;
  to: number;
  scoreMax: number;
}

export async function severityBands(): Promise<SeverityBand[]> {
  return get<SeverityBand[]>("/scoring/bands");
}

/** The allowlist — must-never-alert (FR-AST-03). */
export interface AllowlistRow {
  id: string;
  pattern: string;
  patternType: string;
  source: string;
  note: string;
  noteAr: string;
  addedBy: string;
  addedAt: string;
}

export async function listAllowlist(tenantId: string): Promise<AllowlistRow[]> {
  return get<AllowlistRow[]>("/assets/allowlist", { tenant: tenantId });
}

/** Operator mailboxes and their sending-domain health (AC-M0-06). */
export interface MailboxRow {
  id: string;
  address: string;
  label: string;
  purpose: string;
  transport: string;
  isActive: boolean;
  spf: string;
  dkim: string;
  dmarc: string;
  lastCheckedAt: string | null;
}

export async function listMailboxes(): Promise<MailboxRow[]> {
  return get<MailboxRow[]>("/notifications/mailboxes");
}

/** The worker classes, and how work is actually being executed.
 *
 * `broker.eager` is the honest field: in development Celery runs inline, and
 * a screen implying six separate workers when there is one process would be
 * describing a deployment that does not exist. */
export interface WorkerView {
  broker: {
    mode: string;
    url: string;
    eager: boolean;
    note: string;
    noteAr: string;
  };
  failureThreshold: number;
  failing: Array<{ tenantId: string; consecutiveFailures: number }>;
  classes: Array<{
    id: string;
    label: string;
    labelAr: string;
    /** Honest about the deployment: eager means one process doing
     *  everything, so these are zero rather than an invented count. */
    up: number;
    total: number;
    queue: number;
    purpose: string;
    purposeAr: string;
    whySeparate: string;
  }>;
}

export async function workerView(): Promise<WorkerView> {
  return get<WorkerView>("/detection/workers");
}

export async function platformSettings(): Promise<PlatformSettings> {
  return get<PlatformSettings>("/platform/settings");
}

export interface PackageRow {
  id: string;
  tier: string;
  name: string;
  nameAr: string;
  limits: Record<string, string>;
  /** Advertised but not delivered in this engagement (RISK-04). Held as data
   *  so a package can be shown honestly. */
  roadmapFeatures: string[];
}

export async function listPackages(): Promise<PackageRow[]> {
  return get<PackageRow[]>("/platform/packages");
}

/* ── Agent quality and spend ──────────────────────────────────────────── */

export interface AgentMetrics {
  periodDays: number;
  invocations: number;
  reviewed: number;
  accepted: number;
  rejected: number;
  precision: number | null;
  rejectionRate: number | null;
  unsupportedClaimRate: number | null;
  factClaims: number;
  unsupportedClaims: number;
  schemaInvalid: number;
  unavailable: number;
  spentUsd: number;
  capUsd: number | null;
  paused: boolean;
  /** FR-AI-10 — the gap, made visible rather than inferred. */
  casesMissingEnrichment: number;
  refs: string[];
  /** The gateway actually answering, as it describes itself. `synthetic` is
   *  true while the operator is unbuilt, and the screen says so. */
  gateway: {
    status: string;
    provider: string;
    model: string;
    p95LatencyMs: number;
    synthetic: boolean;
    detail: string;
    detailAr: string;
  };
}

export async function agentMetrics(tenantId?: string): Promise<AgentMetrics> {
  return get<AgentMetrics>("/agents/metrics", { tenant: tenantId });
}

export interface AgentSpendRow {
  scope: string;
  tenantId: string | null;
  period: string;
  spentUsd: number;
  capUsd: number | null;
  invocations: number;
  paused: boolean;
  pausedAt: string | null;
}

export async function agentSpend(): Promise<AgentSpendRow[]> {
  return get<AgentSpendRow[]>("/agents/spend");
}

/* ── Soft reads ───────────────────────────────────────────────────────────
 * The parts of a screen that are decoration rather than content. A dashboard
 * that renders nothing because one tile failed is worse than one with an
 * empty tile — but an authentication failure still propagates, so a signed
 * out user is never shown a page of zeroes. */

export async function maybeIntegrityRun(): Promise<IntegrityRun | null> {
  return softGet<IntegrityRun | null>("/audit/integrity", null);
}

export async function maybeAgentMetrics(tenantId?: string): Promise<AgentMetrics | null> {
  return softGet<AgentMetrics | null>("/agents/metrics", null, { tenant: tenantId });
}

/** Detections and removals per day, for the dashboard sparkline.
 *
 * Aggregated server-side — the client would otherwise have to fetch every
 * case to compute it. Days with no activity come back as zeroes, because a
 * gap in a trend line reads as missing data rather than as a quiet day. */
export async function detectionTrend(
  tenantId?: string,
  days = 30,
): Promise<Array<{ date: string; detected: number; removed: number }>> {
  return softGet<Array<{ date: string; detected: number; removed: number }>>(
    "/cases/trend",
    [],
    { tenant: tenantId, days },
  );
}

/** Per-source collection health, for the dashboard strip.
 *
 * The connector registry rather than the four adapter slots: an operator
 * reading a dashboard wants "Certificate Transparency" and "RDAP", not
 * "feeds" — and the registry already carries the localised name and what
 * stops working when the source is down. The detail line prefers the
 * adapter's own account of itself, which is where `synthetic` surfaces as
 * "no live feed is configured". */
export interface SourceHealthRow {
  id: string;
  label: string;
  labelAr: string;
  status: string;
  detail: string;
  detailAr: string;
}

export async function sourceHealth(): Promise<SourceHealthRow[]> {
  const registry = await softGet<{ items: Integration[] }>("/integrations", { items: [] });
  return registry.items
    .filter((i) => ["collection", "enrichment", "social"].includes(i.category))
    .map((i) => ({
      id: i.id,
      label: i.name,
      labelAr: i.nameAr,
      status: i.status,
      detail: i.lastError ?? i.dependency,
      detailAr: i.lastErrorAr ?? i.dependencyAr,
    }));
}

/** Backup and restore posture (NFR-REL-02).
 *
 * `configured` false means no backup job has reported in — which the health
 * screen states, rather than leaving the card looking merely empty. */
export interface BackupPosture {
  rpoHours: number;
  rtoHours: number;
  lastBackupAt: string | null;
  lastRestoreTestAt: string | null;
  configured: boolean;
  engine: string;
  sizeBytes: number | null;
  note: string;
  noteAr: string;
}

export async function backupPosture(): Promise<BackupPosture> {
  return get<BackupPosture>("/platform/backup");
}

/** Quota positions for the integrations that have one.
 *
 * Derived from the integration registry rather than a separate endpoint:
 * the quota belongs to the integration, and two lists would drift. */
export async function rateLimits(): Promise<
  Array<{
    id: string;
    label: string;
    labelAr: string;
    used: number;
    limit: number;
    window: string;
    resetsAt: string;
  }>
> {
  const { items } = await listIntegrations();
  return items
    .filter((i) => i.rateLimit !== null)
    .map((i) => ({
      id: i.id,
      label: i.name,
      labelAr: i.nameAr,
      used: i.rateLimit!.used,
      limit: i.rateLimit!.limit,
      window: i.rateLimit!.window,
      resetsAt: i.rateLimit!.resetsAt,
    }));
}

/* ── Re-exports kept for the screens ────────────────────────────────────── */

export { OPEN_STATES, SEVERITY_ORDER };

/* ── Self-service onboarding (FR-TEN-07) ───────────────────────────────── */

/** What authorisation the client has lodged, and therefore what we may do.
 *
 * `maySubmitTakedowns` is the field the first-run checklist is built around.
 * A self-registered tenant has nothing on record, which is not a fault — it
 * is the order things happen in, and FR-TEN-06 is why: we cannot file against
 * a brand we cannot show we were authorised to represent. */
export interface PortalBrandAuthorisation {
  recorded: boolean;
  maySubmitTakedowns: boolean;
  authorisingParty?: string;
  authorisingPartyAr?: string;
  documentName?: string;
  documentSha256?: string;
  effectiveFrom?: string;
  expiresAt?: string | null;
  valid?: boolean;
}

export async function portalBrandAuthorisation(): Promise<PortalBrandAuthorisation> {
  return get<PortalBrandAuthorisation>("/portal/brand-authorisation");
}
