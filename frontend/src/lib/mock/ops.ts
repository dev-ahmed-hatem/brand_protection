import type {
  DiscoveredAsset,
  Escalation,
  InboundReply,
  QuotaLimit,
  ReportInstance,
  ScanRun,
  ScoringRule,
} from "../types";

/* Operational, configuration and delivery fixtures. All demonstration data. */

export const SCAN_RUNS: ScanRun[] = [
  { id: "sr-9981", tenantId: "t-alnoor", trigger: "scheduled", startedAt: "2026-11-21T09:00:00Z", durationSec: 412, status: "running", assetsChecked: 61, candidates: 7, errors: 0, source: "ct" },
  { id: "sr-9980", tenantId: "t-tahweel", trigger: "scheduled", startedAt: "2026-11-21T08:40:00Z", durationSec: 288, status: "succeeded", assetsChecked: 41, candidates: 3, errors: 0, source: "nrd" },
  { id: "sr-9979", tenantId: "t-alnoor", trigger: "scheduled", startedAt: "2026-11-21T08:00:00Z", durationSec: 501, status: "succeeded", assetsChecked: 96, candidates: 11, errors: 0, source: "ct" },
  { id: "sr-9978", tenantId: "t-masar", trigger: "manual", startedAt: "2026-11-21T07:35:00Z", durationSec: 196, status: "succeeded", assetsChecked: 28, candidates: 1, errors: 0, source: "nrd" },
  { id: "sr-9977", tenantId: "t-alnoor", trigger: "scheduled", startedAt: "2026-11-21T07:00:00Z", durationSec: 634, status: "partial", assetsChecked: 96, candidates: 9, errors: 2, source: "ct" },
  { id: "sr-9976", tenantId: "t-saafi", trigger: "scheduled", startedAt: "2026-11-21T06:00:00Z", durationSec: 88, status: "succeeded", assetsChecked: 5, candidates: 0, errors: 0, source: "nrd" },
  { id: "sr-9975", tenantId: "t-alnoor", trigger: "retry", startedAt: "2026-11-21T05:12:00Z", durationSec: 742, status: "failed", assetsChecked: 44, candidates: 2, errors: 44, source: "easm" },
  { id: "sr-9974", tenantId: "t-tahweel", trigger: "scheduled", startedAt: "2026-11-21T02:40:00Z", durationSec: 301, status: "succeeded", assetsChecked: 41, candidates: 5, errors: 0, source: "ct" },
  { id: "sr-9973", tenantId: "t-alnoor", trigger: "scheduled", startedAt: "2026-11-21T02:00:00Z", durationSec: 489, status: "succeeded", assetsChecked: 96, candidates: 6, errors: 0, source: "meta" },
  { id: "sr-9972", tenantId: "t-masar", trigger: "scheduled", startedAt: "2026-11-21T01:35:00Z", durationSec: 211, status: "succeeded", assetsChecked: 28, candidates: 2, errors: 0, source: "ct" },
];

export const SOURCE_HEALTH = [
  { id: "ct", label: "Certificate Transparency", labelAr: "شفافية الشهادات", status: "available" as const, detail: "6 logs polled · lag 38s", detailAr: "٦ سجلات · تأخّر ٣٨ ثانية" },
  { id: "nrd", label: "Newly registered domains", labelAr: "النطاقات المُسجَّلة حديثاً", status: "available" as const, detail: "Daily zone ingest · 04:10 UTC", detailAr: "استيراد يومي · ٠٤:١٠ ت.ع" },
  { id: "rdap", label: "RDAP / WHOIS", labelAr: "RDAP / WHOIS", status: "available" as const, detail: "RDAP primary · WHOIS fallback 2%", detailAr: "RDAP أساسي · WHOIS بديل ٢٪" },
  { id: "dns", label: "DNS resolution", labelAr: "تحليل DNS", status: "available" as const, detail: "p95 42ms", detailAr: "٤٢ مللي ثانية" },
  { id: "capture", label: "Page capture", labelAr: "التقاط الصفحات", status: "degraded" as const, detail: "Backlog 14 · concurrency 2 of 2", detailAr: "متأخرات ١٤ · تزامن ٢ من ٢" },
  { id: "meta", label: "Meta Graph API", labelAr: "واجهة Meta Graph", status: "available" as const, detail: "Business discovery · tier 2 access", detailAr: "اكتشاف الأعمال · وصول من الدرجة الثانية" },
  { id: "easm", label: "EASM discovery", labelAr: "اكتشاف الأصول الخارجية", status: "unavailable" as const, detail: "Passive DNS provider returning 503 since 05:12", detailAr: "مزوّد DNS السلبي يعيد 503 منذ ٠٥:١٢" },
];

export const RATE_LIMITS = [
  { id: "meta", label: "Meta Graph API", labelAr: "واجهة Meta Graph", used: 1_840, limit: 4_800, resetsAt: "2026-11-21T12:00:00Z" },
  { id: "rdap", label: "RDAP (Verisign)", labelAr: "RDAP (Verisign)", used: 612, limit: 1_000, resetsAt: "2026-11-21T10:00:00Z" },
  { id: "ct", label: "CT log read", labelAr: "قراءة سجلات الشهادات", used: 22_104, limit: 50_000, resetsAt: "2026-11-22T00:00:00Z" },
  { id: "enrich", label: "Passive DNS", labelAr: "DNS السلبي", used: 0, limit: 2_000, resetsAt: "2026-11-22T00:00:00Z" },
];

export const WORKERS = [
  { id: "scan", label: "Scan workers", labelAr: "عوامل الفحص", up: 6, total: 6, queue: 3 },
  { id: "capture", label: "Capture workers", labelAr: "عوامل الالتقاط", up: 2, total: 2, queue: 14 },
  { id: "score", label: "Scoring workers", labelAr: "عوامل التقييم", up: 2, total: 2, queue: 0 },
  { id: "report", label: "Report workers", labelAr: "عوامل التقارير", up: 1, total: 1, queue: 1 },
  { id: "mail", label: "Mail workers", labelAr: "عوامل البريد", up: 2, total: 2, queue: 0 },
];

export const LLM_STATUS = {
  status: "available" as const,
  model: "claude-opus-5",
  spendUsd: 184.22,
  budgetUsd: 400,
  invocations: 1_842,
  rejectionRate: 0.071,
  p95LatencyMs: 6_400,
};

export const MAILBOXES = [
  { id: "reports", address: "reports@sentinel-mssp.example", status: "available" as const, lastUsed: "2026-11-21T06:00:00Z", purpose: "Report delivery", purposeAr: "تسليم التقارير" },
  { id: "takedowns", address: "takedowns@sentinel-mssp.example", status: "available" as const, lastUsed: "2026-11-21T08:14:00Z", purpose: "Provider correspondence", purposeAr: "مراسلات المزوّدين" },
  { id: "alerts", address: "alerts@sentinel-mssp.example", status: "available" as const, lastUsed: "2026-11-21T06:23:00Z", purpose: "Escalations", purposeAr: "التصعيدات" },
  { id: "noreply", address: "noreply@sentinel-mssp.example", status: "available" as const, lastUsed: "2026-11-21T09:02:00Z", purpose: "System notifications", purposeAr: "إشعارات النظام" },
];

export const BACKUP_STATUS = {
  lastBackupAt: "2026-11-21T03:00:00Z",
  lastRestoreTestAt: "2026-11-09T22:00:00Z",
  rpoHours: 6,
  rtoHours: 4,
  sizeGb: 182.4,
  status: "available" as const,
};

/** 30-day detection and removal series for the dashboard trend. */
export const TREND: Array<{ date: string; detected: number; removed: number }> = [
  { date: "2026-10-23", detected: 6, removed: 2 },
  { date: "2026-10-24", detected: 4, removed: 3 },
  { date: "2026-10-25", detected: 3, removed: 1 },
  { date: "2026-10-26", detected: 7, removed: 2 },
  { date: "2026-10-27", detected: 11, removed: 4 },
  { date: "2026-10-28", detected: 9, removed: 5 },
  { date: "2026-10-29", detected: 8, removed: 6 },
  { date: "2026-10-30", detected: 12, removed: 4 },
  { date: "2026-10-31", detected: 14, removed: 7 },
  { date: "2026-11-01", detected: 5, removed: 8 },
  { date: "2026-11-02", detected: 6, removed: 5 },
  { date: "2026-11-03", detected: 10, removed: 3 },
  { date: "2026-11-04", detected: 13, removed: 6 },
  { date: "2026-11-05", detected: 9, removed: 9 },
  { date: "2026-11-06", detected: 7, removed: 7 },
  { date: "2026-11-07", detected: 4, removed: 5 },
  { date: "2026-11-08", detected: 5, removed: 4 },
  { date: "2026-11-09", detected: 8, removed: 6 },
  { date: "2026-11-10", detected: 15, removed: 5 },
  { date: "2026-11-11", detected: 18, removed: 8 },
  { date: "2026-11-12", detected: 21, removed: 6 },
  { date: "2026-11-13", detected: 16, removed: 11 },
  { date: "2026-11-14", detected: 11, removed: 9 },
  { date: "2026-11-15", detected: 8, removed: 12 },
  { date: "2026-11-16", detected: 9, removed: 7 },
  { date: "2026-11-17", detected: 14, removed: 8 },
  { date: "2026-11-18", detected: 17, removed: 10 },
  { date: "2026-11-19", detected: 19, removed: 6 },
  { date: "2026-11-20", detected: 15, removed: 9 },
  { date: "2026-11-21", detected: 11, removed: 4 },
];

/* ── Review queue inputs ─────────────────────────────────────────────── */

export const ESCALATIONS: Escalation[] = [
  {
    id: "esc-0092",
    caseId: "c-0092",
    tenantId: "t-alnoor",
    raisedAt: "2026-11-21T06:23:00Z",
    holdMinutes: 30,
    remainingMinutes: -167,
    policy: "hold_indefinitely",
    proposedAction:
      "Submit a Meta impersonation report for @alnoor.privatebanking and notify the tenant's fraud desk.",
    proposedActionAr:
      "إرسال تقرير انتحال إلى Meta بشأن @alnoor.privatebanking وإبلاغ وحدة مكافحة الاحتيال لدى العميل.",
    notified: ["soc-lead@sentinel-mssp.example", "l.alharbi@sentinel-mssp.example"],
    secondaryNotified: true,
  },
  {
    id: "esc-0087",
    caseId: "c-0087",
    tenantId: "t-alnoor",
    raisedAt: "2026-11-21T09:14:00Z",
    holdMinutes: 30,
    remainingMinutes: 4,
    policy: "hold_indefinitely",
    proposedAction:
      "Submit the registrar suspension request for alnoor-secure-login.com and report the collection endpoint to Cloudflare.",
    proposedActionAr:
      "إرسال طلب إيقاف النطاق alnoor-secure-login.com إلى المُسجِّل والإبلاغ عن نقطة التجميع إلى Cloudflare.",
    notified: ["soc-lead@sentinel-mssp.example"],
    secondaryNotified: false,
  },
];

export const AMBIGUOUS_REPLIES: InboundReply[] = [
  {
    id: "rep-0113",
    caseId: "c-0081",
    tenantId: "t-alnoor",
    from: "abuse@hostinger.com",
    receivedAt: "2026-11-21T07:52:00Z",
    subject: "RE: Phishing — homoglyph domain xn--lnoorbank-6kf.com (ref AN-2611-0081)",
    excerpt:
      "Thank you for your report. We have forwarded this to the relevant department for assessment. Please note that content hosted by our customers remains their responsibility…",
    excerptAr:
      "نشكركم على تقريركم. أحلنا الأمر إلى القسم المعني للتقييم. ونُشير إلى أن المحتوى الذي يستضيفه عملاؤنا يبقى على مسؤوليتهم…",
    classification: "ambiguous",
    reason:
      "Acknowledges receipt but states no outcome and no timeline. Not classified as a removal confirmation.",
    reasonAr:
      "يُقرّ بالاستلام دون بيان نتيجة أو جدول زمني. ولم يُصنَّف كتأكيد إزالة.",
  },
  {
    id: "rep-0114",
    caseId: "c-0104",
    tenantId: "t-tahweel",
    from: "noc@dynadot.com",
    receivedAt: "2026-11-20T19:31:00Z",
    subject: "RE: Abuse report — tahweel-login-sa.com",
    excerpt:
      "Could you confirm the authorisation under which you are reporting on behalf of the trademark holder? We require this before taking action.",
    excerptAr:
      "هل يمكنكم تأكيد التفويض الذي تبلّغون بموجبه بالنيابة عن مالك العلامة؟ نحتاج ذلك قبل اتخاذ أي إجراء.",
    classification: "ambiguous",
    reason:
      "A request for information, not a decision. Requires an analyst to attach the brand-seed authorisation.",
    reasonAr:
      "طلب معلومات لا قرار. يحتاج إلى محلّل يرفق تفويض العلامة التجارية.",
  },
];

/* ── Reports ─────────────────────────────────────────────────────────── */

export const REPORTS: ReportInstance[] = [
  { id: "r-1", name: "Bank Al-Noor_2026-10_v2", tenantId: "t-alnoor", periodStart: "2026-10-01", periodEnd: "2026-10-31", mode: "detailed", version: 2, template: "Operator standard — detailed", templateVersion: "v4.1", generatedBy: "Layla Al-Harbi", generatedAt: "2026-11-04T08:12:00Z", sha256: "7b19e4c2a8f05d3b61ca974e0fd8213947ab5c6e0d12f8a34b7e9c05d612fa83", status: "issued", language: "en", pages: 48, formats: ["pdf", "csv", "xlsx"] },
  { id: "r-2", name: "Bank Al-Noor_2026-10_v1", tenantId: "t-alnoor", periodStart: "2026-10-01", periodEnd: "2026-10-31", mode: "detailed", version: 1, template: "Operator standard — detailed", templateVersion: "v4.0", generatedBy: "Layla Al-Harbi", generatedAt: "2026-11-02T14:40:00Z", sha256: "2c84f1b9e7d3a0526fb8419c7e2d50ab3f916c84d7e205b1ca9368f04e7db251", status: "superseded", language: "en", pages: 46, formats: ["pdf", "csv"] },
  { id: "r-3", name: "بنك النور_٢٠٢٦-١٠_الملخص التنفيذي", tenantId: "t-alnoor", periodStart: "2026-10-01", periodEnd: "2026-10-31", mode: "executive_summary", version: 1, template: "Operator standard — executive", templateVersion: "v2.3", generatedBy: "Layla Al-Harbi", generatedAt: "2026-11-04T09:05:00Z", sha256: "a41d6f0b28c9e75341fa8b26d0947ec51b38da7f609c2e4851bd73a0fc28e916", status: "issued", language: "ar", pages: 9, formats: ["pdf"] },
  { id: "r-4", name: "Tahweel Pay_2026-10_v1", tenantId: "t-tahweel", periodStart: "2026-10-01", periodEnd: "2026-10-31", mode: "detailed", version: 1, template: "Operator standard — detailed", templateVersion: "v4.1", generatedBy: "Omar Siddiqui", generatedAt: "2026-11-03T11:20:00Z", sha256: "5e2a81cf49b067d3218ae6b40f9c75d1263fb8a0e4d917c6035bf2a8e147dc09", status: "issued", language: "en", pages: 31, formats: ["pdf", "xlsx"] },
  { id: "r-5", name: "Al-Masar Insurance_2026-10_v1", tenantId: "t-masar", periodStart: "2026-10-01", periodEnd: "2026-10-31", mode: "executive_summary", version: 1, template: "Operator standard — executive", templateVersion: "v2.3", generatedBy: "Noura Al-Qahtani", generatedAt: "2026-11-03T15:02:00Z", sha256: "c907e4b18d2a560f3b74c1e9a0d8526fb41379ce08da2f654b107ea93dc26f48", status: "issued", language: "ar", pages: 8, formats: ["pdf"] },
  { id: "r-6", name: "Bank Al-Noor_2026-11_v1", tenantId: "t-alnoor", periodStart: "2026-11-01", periodEnd: "2026-11-21", mode: "detailed", version: 1, template: "Operator standard — detailed", templateVersion: "v4.1", generatedBy: "Layla Al-Harbi", generatedAt: "2026-11-21T09:38:00Z", sha256: "0000000000000000000000000000000000000000000000000000000000000000", status: "generating", progress: 0.62, language: "en", pages: 0, formats: ["pdf", "csv", "xlsx"] },
];

/* ── EASM inventory (client portal) ──────────────────────────────────── */

export const DISCOVERED_ASSETS: DiscoveredAsset[] = [
  { id: "da-1", tenantId: "t-alnoor", host: "online.alnoor.example", classification: "owned_confirmed", firstSeen: "2026-09-02T00:00:00Z", source: "ct", ip: "51.12.44.8", certExpiry: "2027-02-18T00:00:00Z", certIssuer: "DigiCert TLS RSA4096 G5" },
  { id: "da-2", tenantId: "t-alnoor", host: "api.alnoor.example", classification: "owned_confirmed", firstSeen: "2026-09-02T00:00:00Z", source: "ct", ip: "51.12.44.12", certExpiry: "2027-02-18T00:00:00Z", certIssuer: "DigiCert TLS RSA4096 G5" },
  { id: "da-3", tenantId: "t-alnoor", host: "careers.alnoor.example", classification: "owned_confirmed", firstSeen: "2026-09-14T00:00:00Z", source: "ct", ip: "51.12.44.30", certExpiry: "2026-12-09T00:00:00Z", certIssuer: "Let's Encrypt R11" },
  { id: "da-4", tenantId: "t-alnoor", host: "sandbox-uat.alnoor.example", classification: "owned_unconfirmed", firstSeen: "2026-11-14T00:00:00Z", source: "ct", ip: "20.74.18.112", certExpiry: "2027-02-11T00:00:00Z", certIssuer: "Microsoft Azure RSA TLS CA 03" },
  { id: "da-5", tenantId: "t-alnoor", host: "legacy-vpn.alnoor.example", classification: "owned_unconfirmed", firstSeen: "2026-10-30T00:00:00Z", source: "passive_dns", ip: "212.118.9.44", certExpiry: "2026-11-28T00:00:00Z", certIssuer: "Sectigo RSA DV" },
  { id: "da-6", tenantId: "t-alnoor", host: "alnoor.statuspage.io", classification: "third_party", firstSeen: "2026-09-20T00:00:00Z", source: "ct", ip: "52.215.192.133", certExpiry: "2027-04-02T00:00:00Z", certIssuer: "Amazon RSA 2048 M03" },
  { id: "da-7", tenantId: "t-alnoor", host: "mail.alnoor.example", classification: "owned_confirmed", firstSeen: "2026-09-02T00:00:00Z", source: "passive_dns", ip: "51.12.44.60", certExpiry: "2027-02-18T00:00:00Z", certIssuer: "DigiCert TLS RSA4096 G5" },
  { id: "da-8", tenantId: "t-alnoor", host: "promo-q4.alnoor-campaigns.example", classification: "owned_unconfirmed", firstSeen: "2026-11-18T00:00:00Z", source: "ct", ip: "104.18.22.9", certExpiry: "2027-02-16T00:00:00Z", certIssuer: "Google Trust Services WE1" },
  { id: "da-9", tenantId: "t-alnoor", host: "cdn-alnoor.b-cdn.net", classification: "third_party", firstSeen: "2026-10-04T00:00:00Z", source: "passive_dns", ip: "169.150.196.4", certExpiry: "2027-01-22T00:00:00Z", certIssuer: "Let's Encrypt R11" },
  { id: "da-10", tenantId: "t-alnoor", host: "alnoor-insure.example", classification: "not_ours", firstSeen: "2026-11-09T00:00:00Z", source: "ct", ip: "185.53.178.9", certExpiry: "2027-02-07T00:00:00Z", certIssuer: "Let's Encrypt R11" },
];

/* ── Quotas (admin) ──────────────────────────────────────────────────── */

export const QUOTAS: Record<string, QuotaLimit[]> = {
  "t-alnoor": [
    { key: "domains", packageValue: "100", effectiveValue: "150", usage: 96, usageOf: 150, overridden: true, history: [{ at: "2026-10-18T10:22:00Z", by: "Layla Al-Harbi", from: "100", to: "150", reason: "Tenant added two subsidiary brands mid-contract.", reasonAr: "أضاف العميل علامتين تابعتين خلال مدة العقد." }] },
    { key: "handles", packageValue: "100", effectiveValue: "100", usage: 24, usageOf: 100, overridden: false, history: [] },
    { key: "takedowns", packageValue: "Unlimited (fair use)", effectiveValue: "Unlimited (fair use)", usage: 38, overridden: false, history: [] },
    { key: "interval", packageValue: "Hourly", effectiveValue: "Hourly", overridden: false, history: [] },
  ],
  "t-tahweel": [
    { key: "domains", packageValue: "25", effectiveValue: "25", usage: 22, usageOf: 25, overridden: false, history: [] },
    { key: "handles", packageValue: "20", effectiveValue: "20", usage: 19, usageOf: 20, overridden: false, history: [] },
    { key: "takedowns", packageValue: "50", effectiveValue: "50", usage: 31, usageOf: 50, overridden: false, history: [] },
    { key: "interval", packageValue: "Every 6 hours", effectiveValue: "Every 6 hours", overridden: false, history: [] },
  ],
  "t-masar": [
    { key: "domains", packageValue: "25", effectiveValue: "25", usage: 18, usageOf: 25, overridden: false, history: [] },
    { key: "handles", packageValue: "20", effectiveValue: "20", usage: 10, usageOf: 20, overridden: false, history: [] },
    { key: "takedowns", packageValue: "50", effectiveValue: "50", usage: 12, usageOf: 50, overridden: false, history: [] },
    { key: "interval", packageValue: "Every 6 hours", effectiveValue: "Every 12 hours", overridden: true, history: [{ at: "2026-09-30T08:00:00Z", by: "Layla Al-Harbi", from: "Every 6 hours", to: "Every 12 hours", reason: "Tenant requested reduced cadence during their platform migration.", reasonAr: "طلب العميل تقليل الوتيرة أثناء ترحيل منصّته." }] },
  ],
  "t-saafi": [
    { key: "domains", packageValue: "5", effectiveValue: "5", usage: 5, usageOf: 5, overridden: false, history: [] },
    { key: "handles", packageValue: "5", effectiveValue: "5", usage: 3, usageOf: 5, overridden: false, history: [] },
    { key: "takedowns", packageValue: "10", effectiveValue: "10", usage: 1, usageOf: 10, overridden: false, history: [] },
    { key: "interval", packageValue: "Daily", effectiveValue: "Daily", overridden: false, history: [] },
  ],
};

/* ── Scoring rules (admin) ───────────────────────────────────────────── */

export const SCORING_RULES: ScoringRule[] = [
  { id: "sr-cred-form", label: "Live credential input form with brand similarity", labelAr: "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة", weight: 30, enabled: true, mandatory: true, floor: "high", appliesTo: ["phishing", "cloned_login"] },
  { id: "sr-exec-active", label: "Executive impersonation actively messaging targets", labelAr: "انتحال شخصية قيادية مع مراسلة نشطة", weight: 35, enabled: true, mandatory: true, floor: "critical", appliesTo: ["executive_impersonation"] },
  { id: "sr-visual", label: "Visual similarity to a reference brand asset", labelAr: "تشابه بصري مع أصل مرجعي للعلامة", weight: 25, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login", "social_impersonation"] },
  { id: "sr-payment", label: "Payment solicitation observed", labelAr: "رصد طلب مبالغ مالية", weight: 25, enabled: true, mandatory: false, appliesTo: ["social_impersonation", "executive_impersonation"] },
  { id: "sr-homoglyph", label: "Homoglyph or confusable character substitution", labelAr: "إبدال بحروف متشابهة", weight: 22, enabled: true, mandatory: false, appliesTo: ["homoglyph", "typosquat"] },
  { id: "sr-logo", label: "Official logo reused", labelAr: "إعادة استخدام الشعار الرسمي", weight: 20, enabled: true, mandatory: false, appliesTo: ["social_impersonation", "cloned_login", "phishing"] },
  { id: "sr-official-claim", label: "Claims official status", labelAr: "ادعاء صفة رسمية", weight: 18, enabled: true, mandatory: false, appliesTo: ["social_impersonation", "executive_impersonation"] },
  { id: "sr-job-kw", label: "Brand name with recruitment terminology", labelAr: "اسم العلامة مع مصطلحات توظيف", weight: 18, enabled: true, mandatory: false, appliesTo: ["job_fraud"] },
  { id: "sr-offhost", label: "Form action posts to an unrelated host", labelAr: "النموذج يُرسل إلى مُضيف غير ذي صلة", weight: 15, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login"] },
  { id: "sr-age-7", label: "Domain registered within the last 7 days", labelAr: "نطاق مُسجَّل خلال سبعة أيام", weight: 12, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login", "typosquat", "combosquat", "homoglyph"] },
  { id: "sr-brand-title", label: "Brand name in page title or body text", labelAr: "اسم العلامة في العنوان أو النص", weight: 10, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login", "combosquat", "job_fraud"] },
  { id: "sr-obfuscated", label: "Obfuscated JavaScript present", labelAr: "وجود شيفرة JavaScript مُعمّاة", weight: 9, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login"] },
  { id: "sr-mx", label: "Mail exchange records present", labelAr: "وجود سجلات تبادل بريد", weight: 8, enabled: true, mandatory: false, appliesTo: ["phishing", "typosquat", "combosquat"] },
  { id: "sr-favicon", label: "Favicon byte-identical to the official favicon", labelAr: "أيقونة مطابقة تماماً للأيقونة الرسمية", weight: 6, enabled: true, mandatory: false, appliesTo: ["phishing", "cloned_login"] },
  { id: "sr-parked", label: "Parked page with no content", labelAr: "صفحة غير مُستخدمة دون محتوى", weight: 4, enabled: false, mandatory: false, appliesTo: ["parked", "typosquat"] },
];

export const SEVERITY_BANDS = [
  { severity: "critical" as const, from: 95, to: 130 },
  { severity: "high" as const, from: 70, to: 94 },
  { severity: "medium" as const, from: 40, to: 69 },
  { severity: "low" as const, from: 18, to: 39 },
  { severity: "informational" as const, from: 0, to: 17 },
];

/* ── Monitored assets per tenant (admin cadence screen) ─────────────── */

export const MONITORED_ASSETS = [
  { id: "ma-1", tenantId: "t-alnoor", type: "brand_term" as const, label: "Primary brand (Latin)", labelAr: "العلامة الرئيسة (لاتيني)", value: "alnoor", cadence: "hourly" as const, override: true, active: true },
  { id: "ma-2", tenantId: "t-alnoor", type: "brand_term" as const, label: "Primary brand (Arabic)", labelAr: "العلامة الرئيسة (عربي)", value: "بنك النور", cadence: "hourly" as const, override: true, active: true },
  { id: "ma-3", tenantId: "t-alnoor", type: "brand_term" as const, label: "Brand plus bank", labelAr: "العلامة مع كلمة بنك", value: "alnoorbank", cadence: "hourly" as const, override: false, active: true },
  { id: "ma-4", tenantId: "t-alnoor", type: "domain" as const, label: "Primary domain", labelAr: "النطاق الرئيس", value: "alnoor.example", cadence: "every_6h" as const, override: false, active: true },
  { id: "ma-5", tenantId: "t-alnoor", type: "domain" as const, label: "Online banking", labelAr: "الخدمات المصرفية الإلكترونية", value: "online.alnoor.example", cadence: "hourly" as const, override: true, active: true },
  { id: "ma-6", tenantId: "t-alnoor", type: "social_handle" as const, label: "Official Instagram", labelAr: "إنستغرام الرسمي", value: "@alnoorbank", cadence: "every_6h" as const, override: false, active: true },
  { id: "ma-7", tenantId: "t-alnoor", type: "social_handle" as const, label: "Official Facebook", labelAr: "فيسبوك الرسمي", value: "/alnoorbank", cadence: "every_6h" as const, override: false, active: true },
  { id: "ma-8", tenantId: "t-alnoor", type: "executive" as const, label: "Chief Executive", labelAr: "الرئيس التنفيذي", value: "Khalid Al-Rashed", cadence: "every_12h" as const, override: false, active: true },
  { id: "ma-9", tenantId: "t-alnoor", type: "executive" as const, label: "Head of Private Banking", labelAr: "رئيس الخدمات المصرفية الخاصة", value: "Sara Al-Otaibi", cadence: "every_12h" as const, override: false, active: true },
  { id: "ma-10", tenantId: "t-alnoor", type: "email_domain" as const, label: "Corporate mail domain", labelAr: "نطاق البريد المؤسسي", value: "alnoor.example", cadence: "daily" as const, override: false, active: true },
];

export const ALLOWLIST = [
  { id: "al-1", tenantId: "t-alnoor", value: "alnoor.example", note: "Primary domain", noteAr: "النطاق الرئيس", addedBy: "Onboarding", addedByAr: "التهيئة" },
  { id: "al-2", tenantId: "t-alnoor", value: "*.alnoor.example", note: "All owned subdomains", noteAr: "كل النطاقات الفرعية المملوكة", addedBy: "Onboarding", addedByAr: "التهيئة" },
  { id: "al-3", tenantId: "t-alnoor", value: "alnoor.statuspage.io", note: "Third-party status page", noteAr: "صفحة حالة من طرف ثالث", addedBy: "EASM confirmation", addedByAr: "تأكيد اكتشاف الأصول" },
  { id: "al-4", tenantId: "t-alnoor", value: "cdn-alnoor.b-cdn.net", note: "Contracted CDN", noteAr: "شبكة توصيل متعاقد عليها", addedBy: "EASM confirmation", addedByAr: "تأكيد اكتشاف الأصول" },
  { id: "al-5", tenantId: "t-alnoor", value: "51.12.44.0/24", note: "Owned IP range", noteAr: "نطاق عناوين مملوك", addedBy: "Onboarding", addedByAr: "التهيئة" },
  { id: "al-6", tenantId: "t-alnoor", value: "@alnoorbank", note: "Official Instagram handle", noteAr: "مُعرِّف إنستغرام الرسمي", addedBy: "Onboarding", addedByAr: "التهيئة" },
];
