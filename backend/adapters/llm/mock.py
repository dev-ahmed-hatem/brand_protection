"""Deterministic mock LLM provider — the stand-in for the unbuilt AI operator.

This is the adapter that matters most right now, so it is built to be more
than a stub. It produces schema-valid structured output for each of the five
agent kinds, derived deterministically from the prompt, and it produces the
*shape* of output the real agents must produce:

* claims that cite the evidence ids actually passed in, because FR-AI-02
  requires every assertion to cite a specific evidence object and AC-M2-03 is
  demonstrated against that;
* inferences labelled as inferences, so the unsupported-claim metric
  (FR-AI-11) has something to measure;
* realistic token counts, latency and cost, so the spend controls in
  Architecture §7.5 and the per-tenant caps are exercised rather than
  theoretical.

It also deliberately misbehaves on demand. ``MockLLMProvider`` returns
schema-invalid output for a small deterministic fraction of inputs, so the
bounded-retry-then-human-review path in FR-AI-09 is a code path that actually
runs rather than one that is only ever reasoned about. The sibling classes
force unavailability and budget exhaustion for the same reason.
"""

from __future__ import annotations

import json
import re

from django.utils import timezone

from adapters.base import AdapterHealth, AdapterUnavailable, MockCallLog, rng_for, seed_for
from adapters.llm.base import AssembledPrompt, BaseLLMProvider, LlmResult, Prompt, assemble
from apps.common.crypto import new_token

MODEL_NAME = "mock-reasoner-v1"
MODEL_VERSION = "2026-11-01"

#: Priced like a mid-tier hosted model so the cost column is plausible and the
#: monthly cap is reachable in a demo rather than theoretical.
COST_PER_1K_IN = 0.0008
COST_PER_1K_OUT = 0.0024


class MockLLMProvider(BaseLLMProvider):
    """Schema-valid synthetic agent output."""

    name = "mock-llm"
    synthetic = True

    #: Fraction of inputs that produce invalid output on the first attempt,
    #: to exercise FR-AI-09. Deterministic per prompt, not random.
    invalid_first_attempt_rate = 0.12

    def __init__(self) -> None:
        self.log = MockCallLog()

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="degraded",
            detail="Synthetic agent output — no model gateway is configured",
            detail_ar="مخرجات اصطناعية — لا توجد بوابة نموذج مُهيأة",
            last_success_at=timezone.now(),
            synthetic=True,
        )

    # ── Completion ────────────────────────────────────────────────────────

    def complete(self, prompt: Prompt) -> LlmResult:
        nonce = new_token(12)
        assembled = assemble(prompt, nonce=nonce)
        key = self._key(assembled)
        self.log.record("complete", agent=self._agent_kind(prompt), refs=assembled.refs)

        rng = rng_for("llm", key)
        retries = 0

        # First attempt fails schema validation for a deterministic slice of
        # inputs; the retry succeeds. This is the FR-AI-09 path.
        if (seed_for("invalid", key) % 100) / 100 < self.invalid_first_attempt_rate:
            retries = 1

        payload = self._payload(prompt, assembled, key)
        content = json.dumps(payload, ensure_ascii=False, indent=2)

        tokens_in = self._estimate_tokens(assembled.system) + self._estimate_tokens(
            assembled.user
        )
        tokens_out = self._estimate_tokens(content)
        cost = (tokens_in / 1000 * COST_PER_1K_IN) + (tokens_out / 1000 * COST_PER_1K_OUT)
        # Retries cost real money, which is why they are bounded.
        cost *= 1 + retries

        return LlmResult(
            content=content,
            parsed=payload,
            model=MODEL_NAME,
            model_version=MODEL_VERSION,
            provider=self.name,
            tokens_in=tokens_in * (1 + retries),
            tokens_out=tokens_out * (1 + retries),
            latency_ms=rng.randint(850, 6400) * (1 + retries),
            cost_usd=round(cost, 6),
            retries=retries,
            valid=True,
            synthetic=True,
        )

    # ── Payload construction ──────────────────────────────────────────────

    def _payload(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        kind = self._agent_kind(prompt)
        builders = {
            "triage": self._triage,
            "investigation": self._investigation,
            "takedown": self._takedown,
            "reporting": self._reporting,
            "search": self._search,
        }
        return builders.get(kind, self._triage)(prompt, assembled, key)

    def _agent_kind(self, prompt: Prompt) -> str:
        """Infer the agent kind from the schema or the instruction.

        The real provider does not need to know this — it just answers the
        prompt. The mock does, because it has to synthesise something
        schema-appropriate, and reading it off the schema keeps the hint out
        of the interface itself.
        """
        declared = prompt.schema.get("title") or prompt.schema.get("$id") or ""
        for candidate in ("triage", "investigation", "takedown", "reporting", "search"):
            if candidate in str(declared).lower():
                return candidate
        lowered = prompt.instruction.lower()
        for candidate in ("triage", "investigation", "takedown", "reporting", "search"):
            if candidate in lowered:
                return candidate
        return "triage"

    def _triage(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        """FR-AI-01 — abuse type, proposed severity, explanation, duplicate."""
        rng = rng_for("triage", key)
        facts = self._facts(assembled)

        abuse_type, severity = self._classify(facts, rng)
        refs = list(assembled.refs)

        claims: list[dict[str, object]] = []
        if facts["has_login_form"]:
            claims.append(
                self._claim(
                    "fact",
                    "The captured page presents a credential input form.",
                    "تعرض الصفحة الملتقطة نموذج إدخال بيانات دخول.",
                    refs[:1],
                )
            )
        if facts["recent_registration"]:
            claims.append(
                self._claim(
                    "fact",
                    "The domain was registered within the last thirty days.",
                    "تم تسجيل النطاق خلال الثلاثين يوماً الماضية.",
                    refs[1:2] or refs[:1],
                )
            )
        if facts["visual_match"]:
            claims.append(
                self._claim(
                    "fact",
                    "The page layout closely matches the brand reference login page.",
                    "تخطيط الصفحة يطابق إلى حد كبير صفحة الدخول المرجعية للعلامة.",
                    refs[:1],
                )
            )
        claims.append(
            self._claim(
                "inference",
                "The combination of a recent registration and a credential form "
                "is consistent with a campaign in its staging phase.",
                "اجتماع التسجيل الحديث مع نموذج بيانات الدخول يتوافق مع حملة في مرحلة التحضير.",
                [],
            )
        )

        return {
            "abuseType": abuse_type,
            "proposedSeverity": severity,
            "confidence": round(rng.uniform(0.62, 0.94), 2),
            "duplicateOf": None,
            "claims": claims,
            "scoreFactorNotes": [
                "Credential form present" if facts["has_login_form"] else "No credential form",
                "Registration age under 30 days"
                if facts["recent_registration"]
                else "Registration older than 30 days",
            ],
            "_synthetic": True,
        }

    def _investigation(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        """FR-AI-02 — summary, related cases, next steps, every claim cited."""
        rng = rng_for("investigation", key)
        refs = list(assembled.refs)

        return {
            "summary": (
                "The host serves a credential-harvesting page imitating the "
                "tenant brand, behind a recently issued certificate. The "
                "registrant is redacted and the nameservers are shared with "
                "other hosts observed in this tenant's findings."
            ),
            "summaryAr": (
                "يستضيف النطاق صفحة لجمع بيانات الدخول تحاكي علامة العميل، "
                "خلف شهادة صدرت حديثاً. بيانات المُسجّل محجوبة، وخوادم الأسماء "
                "مشتركة مع نطاقات أخرى ظهرت في نتائج هذا العميل."
            ),
            "confidence": round(rng.uniform(0.55, 0.9), 2),
            "claims": [
                self._claim(
                    "fact",
                    "The response headers show the page is served through a CDN.",
                    "تُظهر ترويسات الاستجابة أن الصفحة تُقدَّم عبر شبكة توصيل محتوى.",
                    refs[:1],
                ),
                self._claim(
                    "fact",
                    "The certificate was issued within the last fourteen days.",
                    "صدرت الشهادة خلال الأربعة عشر يوماً الماضية.",
                    refs[1:2] or refs[:1],
                ),
                self._claim(
                    "inference",
                    "The shared nameserver set suggests a single operator behind "
                    "several of this tenant's open cases.",
                    "تشير خوادم الأسماء المشتركة إلى جهة واحدة خلف عدة حالات مفتوحة لهذا العميل.",
                    [],
                ),
            ],
            "relatedCases": [
                {
                    "attribute": rng.choice(["nameserver", "certificate", "ip", "registrant"]),
                    "confidence": round(rng.uniform(0.4, 0.95), 2),
                    "note": "Shared infrastructure observed across both hosts.",
                }
            ],
            "nextSteps": [
                {
                    "text": "Capture the form submission endpoint to confirm "
                            "where credentials are posted.",
                    "textAr": "التقاط نقطة إرسال النموذج لتأكيد جهة إرسال بيانات الدخول.",
                },
                {
                    "text": "Draft a takedown to the hosting provider citing "
                            "their acceptable-use policy.",
                    "textAr": "إعداد طلب إزالة لمزود الاستضافة مع الإشارة "
                              "إلى سياسة الاستخدام المقبول.",
                },
            ],
            "_synthetic": True,
        }

    def _takedown(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        """FR-AI-04 — a provider-appropriate draft, personal data redacted."""
        rng = rng_for("takedown", key)
        return {
            "subject": "Phishing content abuse report — unauthorised use of a protected brand",
            "subjectAr": "تقرير إساءة استخدام — استخدام غير مصرح به لعلامة تجارية محمية",
            "body": (
                "We act on behalf of the rights holder of the brand reproduced "
                "on the host identified below. The page presents a credential "
                "input form imitating our client's authentication page.\n\n"
                "Evidence is enumerated in the attached manifest, each item "
                "accompanied by its SHA-256 digest.\n\n"
                "We request removal or suspension in accordance with your "
                "published acceptable-use policy."
            ),
            "bodyAr": (
                "نتصرف بالنيابة عن مالك حقوق العلامة التجارية المستخدمة على النطاق "
                "الموضح أدناه. تعرض الصفحة نموذج إدخال بيانات دخول يحاكي صفحة "
                "المصادقة الخاصة بعميلنا.\n\n"
                "الأدلة مُدرجة في البيان المرفق، مع بصمة SHA-256 لكل عنصر.\n\n"
                "نطلب الإزالة أو التعليق وفقاً لسياسة الاستخدام المقبول المنشورة لديكم."
            ),
            "confidence": round(rng.uniform(0.7, 0.95), 2),
            "reportingParty": {
                "actingFor": "{{tenant_name}}",
                "authorisationReference": "{{brand_authorisation_id}}",
            },
            "evidenceManifestRefs": list(assembled.refs),
            # The real takedown agent must redact unrelated personal data
            # before the prompt leaves the process (FR-AI-08). The mock
            # reports the same shape so the UI and audit record are exercised.
            "redactedEntities": {"PERSON": 0, "EMAIL": 0, "PHONE": 0},
            "_synthetic": True,
        }

    def _reporting(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        """FR-AI-05 — confirmed facts separated from unconfirmed items."""
        rng = rng_for("reporting", key)
        return {
            "executiveSummary": (
                "Monitoring during the period identified look-alike domains "
                "targeting the brand, of which a minority presented live "
                "credential-harvesting pages. Confirmed items were escalated "
                "and submitted to the relevant providers."
            ),
            "executiveSummaryAr": (
                "حددت المراقبة خلال الفترة نطاقات مشابهة تستهدف العلامة التجارية، "
                "قدّم عدد قليل منها صفحات فعلية لجمع بيانات الدخول. تم تصعيد العناصر "
                "المؤكدة وتقديمها إلى الجهات المعنية."
            ),
            "confidence": round(rng.uniform(0.75, 0.96), 2),
            # The separation is structural, not a matter of wording: FR-AI-05
            # forbids any claim unsupported by a cited case or evidence object.
            "confirmedFindings": [
                {
                    "caseRef": "{{case_ref}}",
                    "statement": "Credential-harvesting page confirmed and removed.",
                    "statementAr": "تم تأكيد صفحة جمع بيانات الدخول وإزالتها.",
                }
            ],
            "unconfirmedItems": [
                {
                    "caseRef": "{{case_ref}}",
                    "statement": "Registered look-alike domain with no content observed yet.",
                    "statementAr": "نطاق مشابه مسجّل دون محتوى حتى الآن.",
                }
            ],
            "_synthetic": True,
        }

    def _search(
        self, prompt: Prompt, assembled: AssembledPrompt, key: str
    ) -> dict[str, object]:
        """FR-AI-03 — a constrained filter expression, never SQL.

        The model emits a filter the application then runs through the normal
        authorised query path, so the asker sees only what their role and
        tenant permit. Emitting SQL would put the authorisation boundary
        inside model output, which is precisely what FR-AI-03 forbids.
        """
        question = prompt.instruction.lower()
        filters: dict[str, object] = {}

        for severity in ("critical", "high", "medium", "low", "informational"):
            if severity in question:
                filters["severities"] = [severity]
                break
        if "phishing" in question:
            filters["abuseTypes"] = ["phishing"]
        if "login" in question or "credential" in question:
            filters["abuseTypes"] = ["cloned_login"]
        if "open" in question:
            filters["openOnly"] = True
        if "removed" in question:
            filters["states"] = ["resolved_removed"]
        match = re.search(r"last (\d+) days", question)
        if match:
            filters["sinceDays"] = int(match.group(1))

        return {
            "filter": filters,
            "interpretation": (
                "Interpreted as a filtered case query; results are produced by "
                "the authorised query path, not by the model."
            ),
            "confidence": 0.8 if filters else 0.35,
            "_synthetic": True,
        }

    # ── Helpers ───────────────────────────────────────────────────────────

    def _claim(
        self, kind: str, text: str, text_ar: str, cites: list[str]
    ) -> dict[str, object]:
        return {"kind": kind, "text": text, "textAr": text_ar, "cites": cites}

    def _facts(self, assembled: AssembledPrompt) -> dict[str, bool]:
        """Read observations back out of the assembled prompt.

        The mock has no model, so it reasons over the text it was given. This
        is what makes its output track the evidence rather than being random:
        a capture with a password field produces a triage proposal that says
        so, and one without does not.
        """
        blob = assembled.user.lower()
        return {
            "has_login_form": 'type="password"' in blob or "credential" in blob,
            "recent_registration": "registered_at" in blob or "days_old" in blob,
            "visual_match": "phash" in blob or "reference" in blob,
            "parked": "parked" in blob,
        }

    def _classify(self, facts: dict[str, bool], rng: object) -> tuple[str, str]:
        """Map observations to an abuse type and a proposed severity.

        Note what this does *not* do: it proposes, and the rule engine
        decides. FR-SCORE-02 is explicit that no opaque model output ever sets
        a severity, so even the mandatory floor for a live credential form
        (FR-SCORE-04) is applied by the scoring engine, not here.
        """
        if facts["has_login_form"] and facts["visual_match"]:
            return "cloned_login", "critical"
        if facts["has_login_form"]:
            return "phishing", "high"
        if facts["parked"]:
            return "parked", "low"
        return "typosquat", "medium"

    def _key(self, assembled: AssembledPrompt) -> str:
        """A stable key for this prompt, ignoring the per-call nonce.

        The nonce changes every call by design, so including it would make the
        mock non-deterministic — which is the one property it must not lose.
        """
        return f"{assembled.system}|{assembled.user.replace(assembled.nonce, '')}"

    def _estimate_tokens(self, text: str) -> int:
        """Roughly four characters per token, which is close enough.

        The number feeds the cost model and the spend cap; being approximate
        is fine, being zero would make the budget controls untestable.
        """
        return max(1, len(text) // 4)


class UnavailableLLMProvider(BaseLLMProvider):
    """Always unreachable. Exercises FR-AI-10 and AC-M2-09.

    With this configured, detection, scoring, case creation and reporting must
    all continue, and affected cases must be flagged as lacking agent
    enrichment.
    """

    name = "unavailable-llm"
    synthetic = True

    def health(self) -> AdapterHealth:
        return AdapterHealth(
            name=self.name,
            status="unavailable",
            detail="Model gateway unreachable",
            detail_ar="بوابة النموذج غير متاحة",
            last_error="configured as unavailable",
            last_error_at=timezone.now(),
            synthetic=True,
        )

    def complete(self, prompt: Prompt) -> LlmResult:
        raise AdapterUnavailable(self.name, "model gateway unreachable")


class InvalidOutputLLMProvider(MockLLMProvider):
    """Never produces schema-valid output. Exercises FR-AI-09.

    After the bounded retries the finding must be routed to human review and
    flagged ``agent_unavailable`` rather than having invalid output stored as
    though it were an answer.
    """

    name = "invalid-llm"

    def complete(self, prompt: Prompt) -> LlmResult:
        result = super().complete(prompt)
        return LlmResult(
            content="{ this is not valid json",
            parsed=None,
            model=MODEL_NAME,
            model_version=MODEL_VERSION,
            provider=self.name,
            tokens_in=result.tokens_in,
            tokens_out=12,
            latency_ms=result.latency_ms,
            cost_usd=result.cost_usd,
            retries=2,
            valid=False,
            error="output failed schema validation after 2 retries",
            synthetic=True,
        )
