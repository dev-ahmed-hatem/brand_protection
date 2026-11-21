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
  | "redirects_to_legitimate";

export type DetectionSource = "ct" | "nrd" | "meta" | "easm" | "manual";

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
  fourEyesRequired: boolean;
  holdMinutes: number;
  timeoutPolicy: "hold_indefinitely" | "auto_proceed";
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
    | "capture_failure";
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
  /** Each claim is either observed (cites evidence) or labelled an inference. */
  claims: Array<{
    text: string;
    textAr: string;
    kind: "fact" | "inference";
    cites: string[];
  }>;
  proposal?: {
    abuseType: AbuseType;
    severity: Severity;
    duplicateOf?: string;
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
  durationSec: number;
  status: "succeeded" | "failed" | "running" | "partial";
  assetsChecked: number;
  candidates: number;
  errors: number;
  source: DetectionSource;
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
  sha256: string;
  status: "issued" | "superseded" | "generating";
  progress?: number;
  language: "en" | "ar";
  pages: number;
  formats: Array<"pdf" | "csv" | "xlsx">;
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
  label: string;
  labelAr: string;
  weight: number;
  enabled: boolean;
  mandatory: boolean;
  floor?: Severity;
  appliesTo: AbuseType[];
}
