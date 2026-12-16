"""Live LLM provider: one HTTP client against the OpenAI-compatible contract.

Option P-1 from ``AI_Build_State.md`` §5, and the gap that document calls
blocking: until this file existed the whole agent layer — redaction, the
nonce-fenced data boundary, spend caps, citation checking, audit, review,
quality metrics — was complete and exercised against a model that did not
exist.

**Why this contract and not a vendor SDK.** ``/v1/chat/completions`` is served
by vLLM, Ollama, llama.cpp, LM Studio and every hosted gateway, which is what
makes the on-premise commitment (SOW §4.3, ADR-008) a change of
``LLM_BASE_URL`` rather than a second code path. It also adds nothing to the
SBOM: ``httpx`` is already a dependency. A vendor-native adapter can be added
later behind the same Protocol if a measurement justifies it — that is what the
Protocol is for.

**What this file is not allowed to do**, from the interface it implements:

* It must not raise on bad model output. FR-AI-09 routes invalid output to
  human review, so a model that returns prose where JSON was asked for is a
  ``valid=False`` result with the raw text recorded, not an exception.
* It must raise :class:`AdapterUnavailable` *only* when the provider is
  unreachable, because FR-AI-10 handles that case differently — the finding is
  flagged, the pipeline continues, and the work is retried rather than
  abandoned.
* It must report tokens in and out, latency, cost, model version and retry
  count, because FR-AI-06 records every one of them per invocation and the
  spend caps are computed from the cost.

**Validation stays with the caller.** ``response_format`` is sent where the
endpoint supports it and it reduces retries, but
``apps.agents.services.validate_output`` remains the authority: the check that
every citation names an evidence id actually shown is ours, and no provider
knows about it.

**Cost is not guessed.** An unpriced model is refused rather than recorded at
zero, because the spend caps are enforced against recorded cost and a zero
price removes them silently. ``LLM_ALLOW_UNPRICED`` exists for a locally hosted
model, where zero is the truth.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from adapters.base import AdapterError, AdapterHealth, AdapterUnavailable
from adapters.llm.base import AssembledPrompt, BaseLLMProvider, LlmResult, Prompt, assemble
from apps.common.crypto import new_token

logger = logging.getLogger(__name__)

#: Cache key prefix for the health read-outs. Bumped when a cached shape
#: changes, so a deploy does not read yesterday's tuple back into today's code.
CACHE_PREFIX = "llm:v1"

#: Status codes that mean "ask again later" rather than "this request is wrong".
#: 429 is the provider's own rate limit; the 5xx range is the provider failing.
_RETRY_AFTER_STATUSES = frozenset({429, 500, 502, 503, 504, 529})

#: Codes that mean the endpoint is there but will not serve us. Treated as
#: unavailability rather than as a bad answer: no amount of re-prompting fixes
#: a revoked key, and FR-AI-10's graceful degradation is the right response.
_NOT_SERVING_STATUSES = frozenset({401, 403, 404})

#: Fenced code blocks a model wraps JSON in when asked for JSON in prose.
#: Stripped before parsing rather than counted as invalid output — the content
#: is right and the wrapper is a formatting habit, and failing on it would send
#: a usable answer to human review.
_FENCE = re.compile(r"^\s*```(?:json)?\s*(?P<body>.*?)\s*```\s*$", re.DOTALL)


def _key(*parts: object) -> str:
    return ":".join([CACHE_PREFIX, *(str(p) for p in parts)])


class HttpLLMProvider(BaseLLMProvider):
    """A model reached over the OpenAI-compatible chat-completions contract.

    One instance per process: adapters are resolved through an ``lru_cache``,
    so the client and its connection pool are reused across invocations rather
    than rebuilt per agent call.
    """

    name = "http-llm"
    synthetic = False

    def __init__(self) -> None:
        self._client: httpx.Client | None = None
        #: Set when the endpoint has rejected a structured-output request, so
        #: the fallback is not re-learned on every subsequent call in this
        #: process. See :meth:`_payload`.
        self._schema_mode_supported = settings.LLM_JSON_SCHEMA_MODE

    # -- Plumbing ----------------------------------------------------------

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            base = (settings.LLM_BASE_URL or "").strip().rstrip("/")
            if not base:
                raise AdapterUnavailable(
                    self.name,
                    "LLM_BASE_URL is not set. This adapter is configured as the "
                    "provider but has no endpoint to call; set the URL, or point "
                    "LLM_PROVIDER back at the mock.",
                )

            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            key = (settings.LLM_API_KEY or "").strip()
            if key:
                headers["Authorization"] = f"Bearer {key}"

            self._client = httpx.Client(
                base_url=base,
                timeout=settings.LLM_HTTP_TIMEOUT,
                headers=headers,
                # Deliberately off. A redirect on a credentialed POST either
                # re-sends the bearer token to another host or silently drops
                # it; neither is something to discover from a 401 in a log.
                follow_redirects=False,
            )
        return self._client

    def _note(self, *, ok: bool, detail: str = "") -> None:
        """Remember the last success and the last failure, for the health screen."""
        now = timezone.now()
        if ok:
            cache.set(_key("health", "ok"), now, timeout=None)
        else:
            cache.set(_key("health", "error"), (now, detail[:500]), timeout=None)

    def health(self) -> AdapterHealth:
        model = settings.LLM_MODEL
        if not (settings.LLM_BASE_URL or "").strip():
            return AdapterHealth(
                name=self.name,
                status="not_configured",
                detail="LLM_BASE_URL is not set; no model gateway to call",
                detail_ar="لم يُضبط عنوان بوابة النموذج",
                synthetic=False,
            )

        last_ok = cache.get(_key("health", "ok"))
        last_error = cache.get(_key("health", "error"))
        error_at, error_detail = last_error if last_error else (None, "")

        status = "available"
        detail = f"Model {model}"
        detail_ar = f"النموذج {model}"
        if error_at and (not last_ok or error_at > last_ok):
            status = "degraded"
            detail = f"Last completion failed: {error_detail}"
            detail_ar = "فشل آخر استدعاء للنموذج"

        # The price and the date it was checked travel with the status,
        # because an unpriced or stale price table makes the spend cap a number
        # rather than a control, and that is not visible from a green dot.
        price_in, price_out = self._prices(fail_if_unknown=False)
        if price_in is None:
            detail += " — no price configured, so spend is recorded as zero"
            detail_ar += " — لا يوجد سعر مُهيأ، وتُسجَّل التكلفة صفراً"
        elif settings.LLM_PRICES_VERIFIED_ON:
            detail += (
                f" — ${price_in}/${price_out} per 1k tokens, "
                f"verified {settings.LLM_PRICES_VERIFIED_ON}"
            )

        return AdapterHealth(
            name=self.name,
            status=status,
            detail=detail,
            detail_ar=detail_ar,
            last_success_at=last_ok,
            last_error_at=error_at,
            last_error=error_detail,
            synthetic=False,
        )

    # -- Pricing -----------------------------------------------------------

    def _prices(self, *, fail_if_unknown: bool = True) -> tuple[float | None, float | None]:
        """Price per 1,000 tokens in and out for the configured model.

        Resolution order: the per-deployment override, then the table in
        settings, then nothing. "Nothing" is refused rather than treated as
        zero, because ``_record_spend`` and the per-tenant caps are computed
        from what this returns — a model priced at zero spends an unlimited
        budget and reports that it spent nothing.
        """
        override_in = settings.LLM_PRICE_PER_1K_IN
        override_out = settings.LLM_PRICE_PER_1K_OUT
        if override_in >= 0 and override_out >= 0:
            return override_in, override_out

        entry = (settings.LLM_PRICES or {}).get(settings.LLM_MODEL)
        if entry:
            return float(entry["in"]), float(entry["out"])

        if settings.LLM_ALLOW_UNPRICED or not fail_if_unknown:
            return (0.0, 0.0) if settings.LLM_ALLOW_UNPRICED else (None, None)

        raise AdapterError(
            f"No price is configured for model {settings.LLM_MODEL!r}. The "
            f"per-tenant and global spend caps (FR-AI-06) are enforced against "
            f"recorded cost, so running unpriced removes them silently. Add the "
            f"model to LLM_PRICES, set LLM_PRICE_PER_1K_IN and "
            f"LLM_PRICE_PER_1K_OUT, or set LLM_ALLOW_UNPRICED=1 if this is a "
            f"locally hosted model whose marginal cost really is zero."
        )

    def _cost(self, tokens_in: int, tokens_out: int) -> float:
        price_in, price_out = self._prices()
        if price_in is None or price_out is None:
            return 0.0
        return round(
            (tokens_in / 1000) * price_in + (tokens_out / 1000) * price_out, 6
        )

    # -- Completion --------------------------------------------------------

    def complete(self, prompt: Prompt) -> LlmResult:
        nonce = new_token(12)
        assembled = assemble(prompt, nonce=nonce)

        # Resolved before the first request so an unpriced model fails at
        # configuration rather than after spending real tokens.
        self._prices()

        attempts = max(1, settings.LLM_MAX_RETRIES + 1)
        started = time.monotonic()
        last: _Attempt | None = None

        for attempt in range(attempts):
            last = self._attempt(prompt, assembled)
            if last.parsed is not None:
                return self._result(
                    assembled=assembled,
                    attempt=last,
                    retries=attempt,
                    started=started,
                    valid=True,
                )

            if attempt + 1 < attempts:
                logger.info(
                    "llm output did not parse, retrying",
                    extra={"attempt": attempt + 1, "reason": last.error},
                )

        # Out of attempts with nothing parseable. Not an exception: FR-AI-09
        # sends this to a human with the raw text attached, and an exception
        # here would instead be recorded as the provider being unreachable,
        # which is a different fault with a different remedy.
        assert last is not None
        self._note(ok=True)  # the provider answered; the answer was unusable
        return self._result(
            assembled=assembled,
            attempt=last,
            retries=attempts - 1,
            started=started,
            valid=False,
        )

    def _attempt(self, prompt: Prompt, assembled: AssembledPrompt) -> _Attempt:
        """One request. Network faults raise; unusable output does not."""
        payload = self._payload(prompt, assembled)

        try:
            response = self.client.post("/chat/completions", json=payload)
        except httpx.TimeoutException as exc:
            self._note(ok=False, detail=f"timeout after {settings.LLM_HTTP_TIMEOUT}s")
            raise AdapterUnavailable(
                self.name, f"Model gateway timed out: {exc}"
            ) from exc
        except httpx.HTTPError as exc:
            self._note(ok=False, detail=str(exc))
            raise AdapterUnavailable(
                self.name, f"Model gateway is unreachable: {exc}"
            ) from exc

        if response.status_code in _RETRY_AFTER_STATUSES:
            self._note(ok=False, detail=f"HTTP {response.status_code}")
            raise AdapterUnavailable(
                self.name,
                f"Model gateway returned HTTP {response.status_code}; the work "
                f"is deferred rather than dropped (FR-AI-10).",
            )

        if response.status_code in _NOT_SERVING_STATUSES:
            self._note(ok=False, detail=f"HTTP {response.status_code}")
            raise AdapterUnavailable(
                self.name,
                f"Model gateway refused the request with HTTP "
                f"{response.status_code}. Check LLM_API_KEY, LLM_BASE_URL and "
                f"LLM_MODEL; re-prompting cannot fix this one.",
            )

        if response.status_code == 400 and self._schema_mode_supported:
            # Some endpoints that serve this contract do not implement
            # `response_format`. Learning that once per process and falling
            # back is better than refusing to work against them, and the
            # fallback costs only the retries the schema mode was saving.
            logger.warning(
                "model gateway rejected structured output; falling back to "
                "plain JSON prompting for the rest of this process",
                extra={"body": response.text[:500]},
            )
            self._schema_mode_supported = False
            return self._attempt(prompt, assembled)

        if response.status_code >= 400:
            self._note(ok=False, detail=f"HTTP {response.status_code}")
            raise AdapterUnavailable(
                self.name,
                f"Model gateway returned HTTP {response.status_code}: "
                f"{response.text[:300]}",
            )

        return self._read(response)

    def _read(self, response: httpx.Response) -> _Attempt:
        """Pull content, usage and model version out of a 200."""
        try:
            body = response.json()
        except ValueError as exc:
            # A 200 that is not JSON is the gateway misbehaving, not the model
            # answering badly.
            self._note(ok=False, detail="response body was not JSON")
            raise AdapterUnavailable(
                self.name, f"Model gateway returned a non-JSON body: {exc}"
            ) from exc

        choices = body.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        content = (message.get("content") or "").strip()

        usage = body.get("usage") or {}
        attempt = _Attempt(
            content=content,
            parsed=None,
            error="",
            tokens_in=int(usage.get("prompt_tokens") or 0),
            tokens_out=int(usage.get("completion_tokens") or 0),
            # Providers disagree about which of these carries the resolved
            # version; `model` on the response is the one every implementation
            # of this contract sets, and it is what FR-AI-06 wants recorded.
            model=str(body.get("model") or settings.LLM_MODEL),
            finish_reason=str((choices[0].get("finish_reason") if choices else "") or ""),
        )

        if not content:
            attempt.error = "the model returned an empty message"
            self._note(ok=True)
            return attempt

        parsed, error = _parse_json_object(content)
        attempt.parsed = parsed
        attempt.error = error
        if parsed is not None:
            self._note(ok=True)
        return attempt

    def _payload(self, prompt: Prompt, assembled: AssembledPrompt) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": settings.LLM_MODEL,
            "messages": [
                {"role": "system", "content": assembled.system},
                {"role": "user", "content": assembled.user},
            ],
            "max_tokens": prompt.max_tokens,
            "temperature": prompt.temperature,
            # No streaming, no tools, no vendor extensions (ADR-008, ADR-009).
            "stream": False,
        }

        if not prompt.schema or not self._schema_mode_supported:
            return payload

        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "agent_output",
                "strict": False,
                "schema": prompt.schema,
            },
        }
        return payload

    def _result(
        self,
        *,
        assembled: AssembledPrompt,
        attempt: _Attempt,
        retries: int,
        started: float,
        valid: bool,
    ) -> LlmResult:
        tokens_in = attempt.tokens_in or _estimate_tokens(
            assembled.system + assembled.user
        )
        tokens_out = attempt.tokens_out or _estimate_tokens(attempt.content)

        return LlmResult(
            content=attempt.content,
            parsed=attempt.parsed,
            model=attempt.model,
            model_version=attempt.model,
            provider=self.name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=int((time.monotonic() - started) * 1000),
            cost_usd=self._cost(tokens_in, tokens_out),
            retries=retries,
            valid=valid,
            error=attempt.error if not valid else "",
            synthetic=False,
        )


class _Attempt:
    """One request's outcome. Mutable because ``_read`` fills it in stages."""

    __slots__ = (
        "content",
        "error",
        "finish_reason",
        "model",
        "parsed",
        "tokens_in",
        "tokens_out",
    )

    def __init__(
        self,
        *,
        content: str,
        parsed: dict[str, Any] | None,
        error: str,
        tokens_in: int,
        tokens_out: int,
        model: str,
        finish_reason: str = "",
    ) -> None:
        self.content = content
        self.parsed = parsed
        self.error = error
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out
        self.model = model
        self.finish_reason = finish_reason


def _parse_json_object(content: str) -> tuple[dict[str, Any] | None, str]:
    """Read a JSON object out of a model's message.

    Three shapes are accepted, in order of how often they turn up:

    1. the bare object, which is what ``response_format`` produces;
    2. the object inside a fenced code block, which is the habit a model falls
       back into when asked for JSON in prose;
    3. the object somewhere inside surrounding commentary, found by brace
       matching — "Here is the analysis: {…}. Let me know if…".

    The third is deliberately last and deliberately narrow: a regex that
    grabbed the first ``{`` to the last ``}`` would happily return a fragment,
    and a fragment that parses is worse than text that does not.

    A JSON *array* at the top level is rejected. Every agent schema is an
    object, and ``validate_output`` would refuse it anyway — saying so here
    gives the reviewer a reason instead of a type error.
    """
    candidate = content.strip()

    fenced = _FENCE.match(candidate)
    if fenced:
        candidate = fenced.group("body").strip()

    for text in (candidate, _first_json_object(candidate)):
        if not text:
            continue
        try:
            value = json.loads(text)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value, ""
        return None, f"the model returned a JSON {type(value).__name__}, not an object"

    return None, "the model's answer was not JSON"


def _first_json_object(text: str) -> str:
    """The first balanced ``{…}`` span, ignoring braces inside strings.

    Written out rather than regexed because JSON nests and regular expressions
    do not, and because a string value containing a brace is ordinary in
    captured page text.
    """
    start = text.find("{")
    if start == -1:
        return ""

    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]

        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]

    return ""


def _estimate_tokens(text: str) -> int:
    """A fallback for an endpoint that reports no ``usage`` block.

    Four characters per token is the usual English approximation and it is
    wrong for Arabic, which is exactly why it is a fallback rather than the
    measurement: a provider that reports usage is believed. Recording an
    estimate is still better than recording zero, because zero would let the
    spend cap pass every call.
    """
    return max(1, len(text) // 4)
