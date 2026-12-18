/* Domain types. These mirror the System Specification so that the mock data
 * layer and the eventual /api/v1/ contracts agree on shape and vocabulary.
 * Where the spec names a state machine, the union here is exhaustive. */

export type Severity = "critical" | "high" | "medium" | "low" | "informational";

export const SEVERITY_ORDER: Severity[] = [
  "critical",
  "high",
  "medium",
  "low",
  "informational",
];

/** FR-CASE-02 */
export type CaseState =
  | "new"
  | "triaged"
  | "investigating"
  | "confirmed"
  | "takedown_drafted"
  | "pending_approval"
  | "submitted"
  | "under_review"
  | "resolved_removed"
  | "resolved_rejected"
  | "closed_false_positive"
  | "closed_no_action"
  | "reopened";

export const OPEN_STATES: CaseState[] = [
  "new",
  "triaged",
  "investigating",
  "confirmed",
  "takedown_drafted",
  "pending_approval",
  "submitted",
  "under_review",
  "reopened",
];

export type AbuseType =
  | "phishing"
  | "cloned_login"
  | "typosquat"
  | "homoglyph"
  | "combosquat"
  | "parked"
  | "job_fraud"
  | "social_impersonation"
  | "executive_impersonation"
  | "cert_anomaly"
  | "subdomain_takeover_risk";

/** FR-DOM-09 */
export type HostingState =
  | "unregistered"
  | "registered_no_dns"
  | "parked"
  | "live_content"
  | "live_login_form"
  | "redirects_to_legitimate"
  /** A social profile, an app listing or a marketplace seller has no hosting
   *  state. Distinct from `unregistered`, which on a non-domain finding would
   *  read as a claim that the account does not exist. */
  | "not_applicable";

export type DetectionSource =
  | "ct"
  | "nrd"
  | "meta"
  | "easm"
  | "manual"
  /** A platform's own search or lookup endpoint. */
  | "social"
  /** An official web-search API, scoped to one platform with `site:`. The only
   *  route to the platforms that removed or never offered a public search. */
  | "websearch";

/** Where a non-domain impersonation lives (FR-CASE-01, FR-SOC-02).
 *
 *  Empty on a domain finding, where the identifier is the address and needs no
 *  qualifying. Required on everything else: a handle is only unique within a
 *  platform, so the same name on two platforms is two accounts. */
export type Platform =
  | "instagram"
  | "facebook"
  | "whatsapp"
  | "x"
  | "linkedin"
  | "tiktok"
  | "snapchat"
  | "youtube"
  | "telegram"
  | "app_store"
  | "google_play"
  | "marketplace";

export type AssetType =
  | "brand_term"
  | "domain"
  | "social_handle"
  | "executive"
  | "email_domain"
  | "app_identifier";

export type Cadence = "hourly" | "every_6h" | "every_12h" | "daily" | "weekly";

export type PackageTier = "basic" | "pro" | "enterprise";

export type TenantLifecycle =
  | "onboarding"
  | "active"
  | "suspended"
  | "offboarding"
  | "closed";

export type Role =
  | "super_admin"
  | "operator_admin"
  | "analyst"
  | "approver"
  | "client_admin"
  | "client_viewer";

/** Milestone tag, surfaced in the UI so a demo never implies that an M3
 *  capability ships with the M1 MVP. */
export type Milestone = "M1" | "M2" | "M3";

export interface Tenant {
  id: string;
  name: string;
  nameAr: string;
  shortName: string;
  sector: string;
  sectorAr: string;
  tier: PackageTier;
  lifecycle: TenantLifecycle;
  /** Where this tenant may legally go next, computed by the service that
   *  owns the transition table (FR-TEN-05). Empty for a closed tenant:
   *  closing is final, because a closed tenant may have been crypto-shredded
   *  and there is nothing to reopen into. */
  lifecycleOptions: TenantLifecycle[];
  /** Two-letter mark used in place of a logo file. */
  mark: string;
  accent: string;
  openCases: number;
  criticalCases: number;
  monitoredAssets: number;
  removedTotal: number;
  takedownsUsed: number;
  takedownsAllowed: number | null;
  cadence: Cadence;
  brandSeedExpires: string | null;
  /** What the authorisation actually is: the document lodged, its SHA-256,
   *  and who granted it (FR-TEN-06). The hash is the reference worth showing
   *  — it is the one a reader can check against the file they hold. */
  brandSeedDocument: string;
  brandSeedSha256: string;
  brandSeedParty: string;
  brandSeedPartyAr: string;
  fourEyesRequired: boolean;
  holdMinutes: number;
  timeoutPolicy: "hold_indefinitely" | "auto_proceed";
  /** This client's own second-factor floor. A floor, not a switch: raising
   *  it compels every user in the tenant, lowering it disables nobody and
   *  only returns the choice to each of them. */
  mfaRequired: boolean;
  /** Per-tenant locale and timezone (FR-I18N-02, FR-TEN-01). A report and an
   *  escalation deadline are both rendered in the tenant's own timezone, so
   *  this is data rather than a platform-wide setting. */
  locale: "en" | "ar";
  timezone: string;
  retentionYears: number;
}

/** FR-SCORE-02 — every score carries its contributing factors and weights. */
export interface ScoreFactor {
  id: string;
  label: string;
  labelAr: string;
  weight: number;
  detail?: string;
  detailAr?: string;
  mandatory?: boolean;
}

export interface EvidenceObject {
  id: string;
  kind:
    | "screenshot_full"
    | "screenshot_viewport"
    | "dom"
    | "headers"
    | "rdap"
    | "dns"
    | "har"
    | "tls"
    | "capture_failure"
    | "profile_screenshot"
    | "profile_metadata";
  capturedAt: string;
  sha256: string;
  chainIndex: number;
  sizeBytes: number;
  agentVersion: string;
  /** Verified on every read and on inclusion in a report (FR-CAP-03). */
  verified: boolean;
  /** Inert payload shown as escaped text, never rendered (FR-CAP-06). */
  payload?: string;
  note?: string;
  noteAr?: string;
  /** What the stored bytes are. Screenshots carry an image type and may be
   *  shown inline; everything else is served as an inert attachment. */
  contentType?: string;
  /** True when the deterministic mock capture adapter produced this rather
   *  than a real browser. Read off the recorded capture agent version, so it
   *  cannot disagree with the artefact. */
  synthetic?: boolean;
  /** Moved to offsite storage under the retention tier (T-06). */
  tiered?: boolean;
}

export interface AgentRun {
  id: string;
  kind: "triage" | "investigation" | "takedown" | "reporting";
  model: string;
  promptTemplate: string;
  confidence: number;
  tokensIn: number;
  tokensOut: number;
  latencyMs: number;
  costUsd: number;
  ranAt: string;
  reviewed: "accepted" | "rejected" | "pending";
  /** Who recorded the decision, and what they said about it. A rejection's
   *  note feeds the evaluation set (FR-AI-12), so it is shown rather than
   *  only stored. */
  reviewedBy?: string | null;
  reviewNote?: string | null;
  /** Why this invocation ended the way it did (FR-AI-09, FR-AI-10). Anything
   *  other than `ok` means there is no proposal to review: the provider was
   *  unreachable, the spend cap was reached, or the output failed validation
   *  after the bounded retries and the finding went to a human instead. */
  outcome?: "ok" | "schema_invalid" | "unavailable" | "budget_exceeded";
  /** True whenever the output came from the mock provider, so a demo is
   *  never mistaken for live model output. */
  synthetic?: boolean;
  /** Each claim is either observed (cites evidence) or labelled an inference. */
  claims: Array<{
    text: string;
    textAr: string;
    kind: "fact" | "inference";
    cites: string[];
  }>;
  /** Present when the run proposed either an abuse type or a severity.
   *  Either half may be absent on its own — the server sends the block if
   *  it has one of them, not both. */
  proposal?: {
    abuseType?: AbuseType | null;
    severity?: Severity | null;
    duplicateOf?: string | null;
  };
  nextSteps?: Array<{ text: string; textAr: string }>;
}

export interface CaseEvent {
  id: string;
  at: string;
  actorKind: "user" | "agent" | "system";
  actor: string;
  action: string;
  actionAr: string;
  from?: CaseState;
  to?: CaseState;
  reason?: string;
  reasonAr?: string;
}

export interface CaseComment {
  id: string;
  at: string;
  author: string;
  role: Role;
  visibility: "internal" | "client_visible";
  body: string;
  bodyAr: string;
}

export interface TakedownDraft {
  id: string;
  provider: string;
  playbook: string;
  channel: "email" | "api" | "web_form_manual";
  state:
    | "drafted"
    | "pending_approval"
    | "approved"
    | "submitted"
    | "acknowledged"
    | "under_review"
    | "removed"
    | "rejected"
    | "no_response"
    | "escalated"
    | "withdrawn";
  subject: string;
  subjectAr: string;
  body: string;
  bodyAr: string;
  draftedBy: string;
  draftedAt: string;
  approvedBy?: string;
  submittedAt?: string;
  daysOpen?: number;
  escalateAfterDays: number;
  sandbox: boolean;
  manifest: Array<{ evidenceId: string; label: string; labelAr: string; sha256: string }>;
  /** Computed by the server for the signed-in principal: the approve
   *  capability, plus four-eyes where the tenant requires it. For deciding
   *  what to render only — the server re-checks on the call itself. */
  canApprove: boolean;
}

/** One legal next state, with what drawing the control for it requires. */
export interface CaseStateOption {
  state: CaseState;
  /** Closing and rejecting demand an explanation; forward progress does not.
   *  The form marks these so the user is told before being refused. */
  reasonRequired: boolean;
  /** The capability the move needs. Checked against the principal's own list
   *  to disable a control with a stated cause rather than hide it; the
   *  endpoint re-checks regardless (FR-RBAC-02). */
  capability: string;
}

export interface Case {
  id: string;
  ref: string;
  tenantId: string;
  identifier: string;
  /** Punycode form where the identifier is an IDN (FR-DOM-02). */
  punycode?: string;
  confusable?: boolean;
  severity: Severity;
  severityOverriddenBy?: string;
  state: CaseState;
  abuseType: AbuseType;
  hostingState: HostingState;
  source: DetectionSource;
  /** Empty for a domain, where the identifier is the address and needs no
   *  qualifying. Set on every non-domain channel, because a handle is only
   *  unique within a platform (FR-CASE-01). */
  platform: Platform | "";
  milestone: Milestone;
  firstDetected: string;
  lastSeen: string;
  detections: number;
  assignee?: string;
  score: number;
  scoreMax: number;
  factors: ScoreFactor[];
  evidence: EvidenceObject[];
  agentRuns: AgentRun[];
  events: CaseEvent[];
  comments: CaseComment[];
  takedown?: TakedownDraft;
  /** The transitions this case may legally make next, computed by the server
   *  from the state machine that owns them (FR-CASE-02). The screen draws its
   *  state control from this rather than keeping a copy of the table: a
   *  second copy here would be a second implementation of the rule, and the
   *  one on screen is the one nobody tests. Empty on the portal — a client
   *  does not run the workflow. */
  stateOptions: CaseStateOption[];
  campaignId?: string;
  relatedCaseIds?: Array<{ id: string; attribute: string; attributeAr: string; confidence: number }>;
  /** Registration and infrastructure enrichment. */
  whois: {
    registrar: string;
    registrant: string | null;
    registeredAt: string;
    nameservers: string[];
    ip: string;
    asn: string;
    country: string;
    mx: boolean;
    certIssuer: string | null;
    certFirstSeen: string | null;
    redirectChain: string[];
    finalUrl: string;
  };
  visual: {
    phash: number;
    clip: number;
    vision?: number;
    reference: string;
  };
  remediationConfirmedBy?: string;
  remediationConfirmedAt?: string;
  /** Set when the model gateway was unavailable at detection (FR-AI-10). */
  agentEnrichmentMissing?: boolean;
}

export interface ScanRun {
  id: string;
  tenantId: string;
  trigger: "scheduled" | "manual" | "retry";
  startedAt: string;
  /** Null only while the run is still going. The API builds this field and
   *  its schema used to drop it, so for a while every run looked unfinished
   *  to anything that asked. */
  finishedAt: string | null;
  durationSec: number;
  status: "succeeded" | "failed" | "running" | "partial";
  assetsChecked: number;
  candidates: number;
  /** Candidates that became findings. `candidates` counts everything the run
   *  looked at, which on a permutation sweep is overwhelmingly rejections —
   *  so showing one without the other reads as a scan that found nothing. */
  findingsRaised: number;
  errors: number;
  /** The first few failures, newline separated, as the run recorded them. A
   *  run can be `partial` with real findings in it (FR-SCH-06), and this is
   *  the difference between "some of it did not work" and "it did not run". */
  errorSummary: string;
  source: DetectionSource;
  /** The feed implementation in force — `mock` in this deployment. Shown so a
   *  green scan history cannot imply a live upstream. */
  provider: string;
}

/** One thing a scan looked at, raised or rejected (Architecture §4.1).
 *
 * The rejections are the useful half. "Why did we not raise this?" is asked
 * far more often than it sounds, and the reason is recorded at the moment of
 * the decision rather than re-derived later from a domain that has since
 * changed hands. */
export interface ScanCandidate {
  id: string;
  rawValue: string;
  normalisedValue: string;
  source: string;
  permutationKind: string;
  observedAt: string;
  raised: boolean;
  rejectedReason: string | null;
  rejectedDetail: string | null;
  /** The monitored asset the candidate was generated from, by label. */
  asset: string | null;
}

export type ReportFormat = "pdf" | "csv" | "xlsx";

/** One section of a report template.
 *
 * `locked` sections cannot be removed and the server forces them back on
 * before writing a version: a report that can drop its own evidence
 * manifest or methodology note is not one a client can rely on. */
export interface ReportSection {
  id: string;
  label: string;
  labelAr: string;
  included: boolean;
  locked?: boolean;
}

export interface ReportInstance {
  id: string;
  name: string;
  tenantId: string;
  periodStart: string;
  periodEnd: string;
  mode: "detailed" | "executive_summary";
  version: number;
  template: string;
  templateVersion: string;
  generatedBy: string;
  generatedAt: string;
  issuedAt: string | null;
  sha256: string;
  status: "issued" | "superseded" | "generating" | "failed";
  progress?: number;
  language: "en" | "ar";
  pages: number;
  formats: ReportFormat[];
  /** The version that replaced this one, if any (AC-M1-07). */
  supersededBy: string | null;
  /** Cases the report covers, frozen at generation. */
  coveredCases: number;
  /** FR-CAP-03 — false when a cited evidence object no longer verifies.
   *  A report in that state is not presented as clean. */
  evidenceVerified: boolean;
  /** Publication, read off the correspondence it produced. `publishedAt` is
   *  null until it goes out; an issued report is never re-sent, so this is
   *  what decides whether the control is offered at all. */
  publishedAt: string | null;
  recipientCount: number;
  /** cc and bcc from the distribution list, which the operator does not
   *  choose at the moment of sending. */
  ccCount: number;
  deliveryStatus: string | null;
  deliveryError: string | null;
  /** True when it went through the mock transport. */
  deliverySandbox: boolean | null;
}

/** One output file of one report (`GET /reports/{id}`). */
export interface ReportArtifact {
  id: string;
  format: ReportFormat;
  byteSize: number;
  sha256: string;
  createdAt: string;
}

/** A report with its artefacts and every earlier version of the same name. */
export interface ReportDetail extends ReportInstance {
  artifacts: ReportArtifact[];
  history: ReportInstance[];
}

export interface DiscoveredAsset {
  id: string;
  tenantId: string;
  host: string;
  classification:
    | "owned_confirmed"
    | "owned_unconfirmed"
    | "third_party"
    | "not_ours";
  firstSeen: string;
  source: "ct" | "passive_dns";
  ip: string;
  certExpiry: string | null;
  certIssuer: string | null;
}

export interface QuotaLimit {
  key: "domains" | "handles" | "takedowns" | "interval";
  packageValue: string;
  effectiveValue: string;
  usage?: number;
  usageOf?: number;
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

export interface Escalation {
  id: string;
  caseId: string;
  tenantId: string;
  raisedAt: string;
  holdMinutes: number;
  /** Minutes remaining; negative means the hold window has expired. */
  remainingMinutes: number;
  policy: "hold_indefinitely" | "auto_proceed";
  proposedAction: string;
  proposedActionAr: string;
  notified: string[];
  secondaryNotified: boolean;
}

export interface InboundReply {
  id: string;
  caseId: string;
  tenantId: string;
  from: string;
  receivedAt: string;
  subject: string;
  excerpt: string;
  excerptAr: string;
  classification: "ambiguous";
  reason: string;
  reasonAr: string;
}

export interface ScoringRule {
  id: string;
  /** The predicate this rule is bound to in the engine. Stable, and what the
   *  catalogue health check reports against, so it is shown. */
  code: string;
  label: string;
  labelAr: string;
  /** Points contributed when the factor is present. May be negative —
   *  "redirects to the legitimate site" subtracts. */
  weight: number;
  enabled: boolean;
  /** FR-SCORE-04/05 — cannot be disabled, and forces `floor` when it fires
   *  whatever the arithmetic says. */
  mandatory: boolean;
  floor?: Severity;
  appliesTo: AbuseType[];
  description: string;
  updatedBy: string | null;
  updatedAt: string | null;
}

/** One factor of a *simulated* score: a rule that fired, and what it
 *  contributed.
 *
 *  Distinct from `ScoreFactor` above, which is a stored factor on a case and
 *  carries its own row id. This one has never been written down — it is the
 *  engine's answer about a hypothetical — so it is identified by the rule
 *  that produced it instead. */
export interface SimulatedFactor {
  code: string;
  /** The rule that produced it, so a factor can be read back to the control
   *  that changes it. Null only for a factor from a rule since removed. */
  ruleId: string | null;
  label: string;
  labelAr: string;
  weight: number;
  contribution: number;
  detail: string;
  mandatory: boolean;
}

/** What the engine makes of a hypothetical observation (FR-SCORE-03). */
export interface ScoreSimulation {
  score: number;
  scoreMax: number;
  severity: Severity;
  /** The rule whose floor applied, if the arithmetic was overridden. */
  floorFrom: string | null;
  floorSeverity: Severity | null;
  factors: SimulatedFactor[];
  /** Keys the engine did not recognise, named rather than dropped silently. */
  ignoredKeys: string[];
}

/* ─────────────────────────────────────────────────────────────────────────
 * Identity, platform configuration and integration types.
 *
 * Same rule as above: where the specification names a state machine or an
 * enumeration, the union here is exhaustive, so an unhandled value is a
 * compile error rather than a blank cell on a screen.
 * ───────────────────────────────────────────────────────────────────────── */

/** A user account. One type covers operator staff and tenant portal users;
 *  `tenantId` is null exactly when `scope` is `operator` (FR-ADM-09). */
export interface PlatformUser {
  id: string;
  name: string;
  nameAr: string;
  initials: string;
  email: string;
  role: Role;
  scope: "operator" | "tenant";
  /** Null for operator staff, who are not scoped to one tenant. */
  tenantId: string | null;
  status: "active" | "invited" | "suspended";
  /** MFA is mandatory for operator users (NFR-SEC-04) and recommended for
   *  tenant users, so a false here means different things in each scope. */
  mfaEnrolled: boolean;
  mfaMethod: "totp" | "webauthn" | null;
  lastSignInAt: string | null;
  /** When the password was last set, by any route. Null for an account that
   *  has never had a usable one — an invitation not yet accepted. */
  passwordChangedAt: string | null;
  createdAt: string;
  locale: "en" | "ar";
  timezone: string;
}

/** An authenticated session. Listed on the security screens so a user can
 *  see and revoke their own (NFR-SEC-05). */
export interface UserSession {
  id: string;
  userId: string;
  device: string;
  browser: string;
  ip: string;
  location: string;
  locationAr: string;
  startedAt: string;
  lastSeenAt: string;
  /** The session doing the asking. Never offered for revocation. */
  current: boolean;
}

/** A registered second factor. */
export interface MfaDevice {
  id: string;
  userId: string;
  label: string;
  method: "totp" | "webauthn";
  addedAt: string;
  lastUsedAt: string | null;
  primary: boolean;
}

/** Per-tenant API credential (FR-API-03). The secret is shown once at
 *  creation and never again — only the prefix is kept for display. */
export interface ApiKey {
  id: string;
  label: string;
  tenantId: string;
  /** First characters of the key, enough to identify it in a log. */
  prefix: string;
  scopes: ApiScope[];
  createdBy: string;
  createdAt: string;
  lastUsedAt: string | null;
  expiresAt: string | null;
  /** Requests per minute (FR-API-04). */
  rateLimitPerMin: number;
  usedLastHour: number;
  status: "active" | "revoked" | "expired";
}

export type ApiScope =
  | "findings:read"
  | "cases:read"
  | "cases:write"
  | "reports:read"
  | "assets:write"
  | "webhooks:manage";

export const API_SCOPES: ApiScope[] = [
  "findings:read",
  "cases:read",
  "cases:write",
  "reports:read",
  "assets:write",
  "webhooks:manage",
];

export type WebhookEvent =
  | "finding.created"
  | "finding.severity_changed"
  | "case.state_changed"
  | "escalation.triggered"
  | "escalation.decided"
  | "takedown.submitted"
  | "takedown.resolved"
  | "report.published";

export const WEBHOOK_EVENTS: WebhookEvent[] = [
  "finding.created",
  "finding.severity_changed",
  "case.state_changed",
  "escalation.triggered",
  "escalation.decided",
  "takedown.submitted",
  "takedown.resolved",
  "report.published",
];

/** Outbound webhook endpoint (FR-API-05). */
export interface WebhookEndpoint {
  id: string;
  tenantId: string;
  url: string;
  events: WebhookEvent[];
  /** Displayed as a prefix only; the signing secret is write-once. */
  secretPrefix: string;
  status: "active" | "paused" | "failing";
  createdAt: string;
  lastDeliveryAt: string | null;
  /** Rolling 24h counters, which is what separates a quiet endpoint from a
   *  broken one. */
  delivered24h: number;
  failed24h: number;
  consecutiveFailures: number;
}

export interface WebhookDelivery {
  id: string;
  endpointId: string;
  event: WebhookEvent;
  objectId: string;
  at: string;
  attempt: number;
  maxAttempts: number;
  httpStatus: number | null;
  latencyMs: number | null;
  outcome: "delivered" | "retrying" | "failed";
  /** Present when the outcome is not `delivered`. */
  error?: string;
  errorAr?: string;
  nextRetryAt?: string;
}

/** A SIEM forwarding target for one tenant (FR-API-06).
 *
 *  Per-tenant rather than platform-wide: a client's events go to a client's
 *  collector, and there is no shared one to fall back to. */
export interface CefTarget {
  id: string;
  host: string;
  port: number;
  protocol: "tls" | "tcp" | "udp";
  isActive: boolean;
  lastSentAt: string | null;
  lastError: string | null;
  /** Rolling 24h counters, which is what separates a quiet collector from
   *  an unreachable one. */
  sent24h: number;
  failed24h: number;
}

/** A configured external dependency, carrying the health an operator needs
 *  to tell "nothing to report" from "nothing arriving" (FR-API-07). */
export interface Integration {
  id: string;
  name: string;
  nameAr: string;
  category: "collection" | "enrichment" | "social" | "mail" | "ai" | "outbound" | "identity";
  /** What stops working when this is down, in operational terms. */
  dependency: string;
  dependencyAr: string;
  status: "available" | "degraded" | "unavailable" | "not_configured";
  authKind: "api_key" | "oauth_app" | "service_account" | "none" | "oidc";
  /** Null where the integration has no quota. */
  rateLimit: { used: number; limit: number; window: string; resetsAt: string } | null;
  retries24h: number;
  lastSuccessAt: string | null;
  lastErrorAt: string | null;
  lastError: string | null;
  lastErrorAr: string | null;
  milestone: Milestone;
  /** Tenant-scoped integrations are configured per tenant (CEF, webhooks). */
  perTenant: boolean;
  /** Which implementation is actually in force, as a dotted path. While the
   *  real providers are unbuilt this names the mock — which is the thing that
   *  stops a dashboard of green dots implying live integrations. Null for a
   *  connector with no adapter behind it at all. */
  adapter: string | null;
}

/** Audit record (FR-AUD-03). `before` and `after` render as recorded — the
 *  audit log never re-formats a stored value. */
export interface AuditEntry {
  id: string;
  at: string;
  actorKind: "user" | "agent" | "system";
  actor: string;
  actorAr: string;
  actorRole: Role | null;
  tenantId: string | null;
  category:
    | "auth"
    | "config"
    | "case"
    | "takedown"
    | "escalation"
    | "report"
    | "data_access"
    | "scan"
    | "agent";
  action: string;
  actionAr: string;
  objectType: string;
  objectId: string;
  before?: string;
  after?: string;
  /** Separates an action taken on timer expiry from a human decision
   *  (FR-AUD-05). */
  decision?: "human_approved" | "acted_on_timeout";
  correlationId: string;
  ip: string | null;
  /** Position in the per-tenant hash chain (FR-AUD-04). */
  chainIndex: number;
  sha256: string;
}

/** In-app notification mirroring an email (FR-COM-10). */
export interface Notification {
  id: string;
  at: string;
  kind: "escalation" | "approval" | "reply" | "report" | "system" | "quota";
  severity: Severity | null;
  title: string;
  titleAr: string;
  body: string;
  bodyAr: string;
  tenantId: string | null;
  href: string | null;
  read: boolean;
  /** When the matching email went out, so the two channels can be seen to
   *  agree. */
  emailedAt: string | null;
}

/** One row of the notification preference matrix. */
export interface NotificationPreference {
  id: string;
  label: string;
  labelAr: string;
  detail: string;
  detailAr: string;
  inApp: boolean;
  email: boolean;
  /** Some notifications cannot be switched off: an escalation nobody sees
   *  is the failure the hold timer exists to prevent. */
  locked?: boolean;
}

/** Report template (FR-ADM-04). */
export interface ReportTemplate {
  id: string;
  name: string;
  nameAr: string;
  version: string;
  /** Tenants this template is assigned to; empty means unassigned. */
  assignedTo: string[];
  mode: "detailed" | "executive_summary" | "both";
  languages: Array<"en" | "ar">;
  sections: Array<{ id: string; label: string; labelAr: string; included: boolean; locked?: boolean }>;
  updatedBy: string;
  updatedAt: string;
  status: "published" | "draft";
}

/** Per-tenant, per-report-type CC and BCC list (FR-ADM-05, FR-COM-04). */
export interface CcList {
  id: string;
  tenantId: string;
  reportType: "monthly" | "quarterly" | "incident" | "takedown_update";
  cc: string[];
  bcc: string[];
  updatedBy: string;
  updatedAt: string;
}

/** Provider playbook (FR-ADM-11): how a takedown is addressed, to whom, in
 *  what tone, and when it escalates. */
export interface ProviderPlaybook {
  id: string;
  provider: string;
  providerAr: string;
  kind:
    | "registrar"
    | "registry"
    | "hosting"
    | "social"
    | "cdn"
    | "app_store"
    | "marketplace";
  channel: "email" | "api" | "web_form_manual";
  destination: string;
  /** The abuse types this playbook is selected for, resolved: an empty
   *  `applies_to` means *any*, and the server expands it to the whole
   *  vocabulary so a reader sees what will actually match. */
  appliesTo: AbuseType[];
  /** Whether that list is the expansion of "any" rather than a choice.
   *
   *  The distinction only matters to the editor, and it matters a lot:
   *  saving the expanded list back would pin a playbook that matched
   *  anything to today's eleven types, and the next abuse type added to the
   *  platform would silently stop selecting it. */
  appliesToAll: boolean;
  escalateAfterDays: number;
  expectedResponseDays: number;
  escalationPath: string;
  escalationPathAr: string;
  requiresBrandSeed: boolean;
  policyCitation: string | null;
  /** The wording sent to the provider, or empty where the built-in default
   *  in `render_from_template` is used. Editable here, which is why the read
   *  serves it: an editor that could not show the current text could only
   *  replace it blind. */
  subjectTemplate: string;
  bodyTemplate: string;
  subjectTemplateAr: string;
  bodyTemplateAr: string;
  /** Observed outcomes — what makes one playbook worth keeping over another. */
  submitted90d: number;
  removed90d: number;
  rejected90d: number;
  /** Rounded server-side. Zero when nothing has been submitted, which is not
   *  the same as a provider that never removes anything — the screen says
   *  which of the two it is looking at. */
  removalRate: number;
  medianHours: number;
  /** When the outcome figures were last written. Named "as of" rather than
   *  "recomputed at" because they also move incrementally as takedowns
   *  resolve, so currency is the only thing the timestamp can promise.
   *  Null for a playbook that has no outcome row yet. */
  outcomesAsOf: string | null;
  language: "en" | "ar" | "both";
  isActive: boolean;
  /** Null for a playbook written by the seed or a management command rather
   *  than by a person. */
  updatedBy: string | null;
  updatedAt: string;
}

/** A tenant's position in the fair scheduler (FR-SCH-05). */
export interface TenantQueue {
  tenantId: string;
  /** Resolved from asset override → tenant+type → tenant default → package
   *  minimum (FR-SCH-02). */
  effectiveCadence: Cadence;
  cadenceSource: "asset_override" | "tenant_asset_type" | "tenant_default" | "package_minimum";
  nextRunAt: string;
  lastRunAt: string;
  queued: number;
  running: number;
  /** Share of worker time this tenant is currently getting. */
  sharePct: number;
  /** Consecutive failures; an alert is raised at the configured threshold
   *  (FR-SCH-08, default 3). */
  consecutiveFailures: number;
  backoffUntil: string | null;
  paused: boolean;
}

/** An asynchronous export (FR-FDB-03/04). */
export interface ExportJob {
  id: string;
  tenantId: string;
  kind: "detailed" | "summary";
  format: "csv" | "xlsx" | "json";
  requestedBy: string;
  requestedAt: string;
  rows: number | null;
  status: "queued" | "running" | "ready" | "expired" | "failed";
  progress: number;
  /** Download links are time-limited (FR-FDB-04). */
  expiresAt: string | null;
  sha256: string | null;
  /** Ready *and* not yet lapsed. Decided server-side, because the clock the
   *  link expires against is the server's. */
  downloadable: boolean;
  /** Why it failed, when it did. Shown instead of a retry control: the
   *  reason is what tells an operator whether retrying would help. */
  error: string | null;
}

/** Suppressed false positive (FR-AST-04). */
export interface SuppressionEntry {
  id: string;
  tenantId: string;
  value: string;
  caseRef: string;
  reason: string;
  reasonAr: string;
  suppressedBy: string;
  suppressedAt: string;
  expiresAt: string;
  /** A suppression lifts early if the subject materially changed. */
  reRaiseOnChange: boolean;
  /** Whether it is still silencing anything. A lifted or expired entry is
   *  kept rather than deleted: it is the record of a judgement somebody
   *  made, and the audit question is usually "who decided this was nothing",
   *  which a deleted row cannot answer. */
  active: boolean;
  liftedAt: string | null;
  liftedReason: string | null;
}

/** Platform-wide settings, presented as configuration rather than as code
 *  constants — which is the claim the settings screen has to support. */
export interface PlatformSettings {
  session: { absoluteHours: number; idleMinutes: number; invalidateOnRoleChange: boolean };
  mfa: { operatorRequired: boolean; tenantRequired: boolean; methods: Array<"totp" | "webauthn"> };
  retention: { years: number; archiveThenPurge: boolean; cryptoShredding: boolean };
  locale: { defaultLocale: "en" | "ar"; timezone: string; numerals: "latn" };
  mail: {
    transport: "microsoft_graph" | "smtp";
    accessPolicy: string;
    accessPolicyAr: string;
    spf: "pass" | "fail";
    dkim: "pass" | "fail";
    dmarc: "pass" | "fail" | "none";
    policy: string;
  };
  secrets: {
    masterKeySource: string;
    masterKeySourceAr: string;
    lastRotatedAt: string;
    rotationDueAt: string;
    wrappedKeys: number;
  };
  capture: { sandboxed: boolean; egress: "restricted" | "open"; readOnlyRoot: boolean; concurrency: number };
}
