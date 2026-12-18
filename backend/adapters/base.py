"""Adapter plumbing: resolution, health, and the deterministic mock seed.

Every external dependency in the platform sits behind one of five interfaces
— feeds, capture, LLM, mail and social — and each has both a real
implementation and a mock one. Which is in force is a dotted path in settings
and nothing else; no caller knows which answered.

The mock remains the default in ``base.py`` for three reasons that are not
"the real one is unfinished": a checkout has to run with no API key, no mailbox
and no browser; the test suite asserts on values, which needs them to be
deterministic; and ``seed_demo`` drives the whole pipeline through them to
build a demonstration whose hash chains and score factors are internally
consistent. The deployment modules point at the live classes.

Two things make the mocks worth more than stubs:

**They are deterministic.** Everything is derived from a seed hashed out of
the inputs, so the same domain produces the same WHOIS, the same screenshot
bytes and the same scoring factors on every run, on every machine. A demo is
reproducible, a test can assert on values, and a screenshot in a bug report
still matches tomorrow.

**They are honest.** Every mock result carries ``synthetic=True`` and names
itself in the agent version / provider field, and that flag reaches the UI. A
mock that was indistinguishable from a real capture would eventually be
mistaken for one, and the first time that happens is in front of a client.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from django.conf import settings
from django.utils.module_loading import import_string

#: Fixed so a seeded sequence is stable across processes and releases. Changing
#: it changes every mock value in the system, which is why it is a constant
#: here rather than drawn from SECRET_KEY.
MOCK_EPOCH = "brand-protection-mock-v1"


class AdapterError(RuntimeError):
    """An adapter could not do what was asked of it."""


class AdapterUnavailable(AdapterError):
    """The external dependency is unreachable.

    Distinguished from every other failure because FR-AI-10 and FR-SCH-06 both
    turn on it: an unavailable provider degrades gracefully and defers work,
    where a malformed response is a bug to be fixed.
    """

    def __init__(self, adapter: str, detail: str = "") -> None:
        super().__init__(detail or f"{adapter} is unavailable")
        self.adapter = adapter
        self.detail = detail


@dataclass(frozen=True, slots=True)
class AdapterHealth:
    """What the integrations screen needs to tell quiet from broken.

    FR-API-07 is the requirement: an operator must be able to distinguish
    "nothing to report" from "nothing arriving". A single status word cannot,
    so the quota position and the last success both travel with it.
    """

    name: str
    status: str  # available | degraded | unavailable | not_configured
    detail: str = ""
    detail_ar: str = ""
    last_success_at: datetime | None = None
    last_error_at: datetime | None = None
    last_error: str = ""
    rate_limit_used: int = 0
    rate_limit_total: int | None = None
    rate_limit_window: str = ""
    synthetic: bool = False

    @property
    def configured(self) -> bool:
        return self.status != "not_configured"


class Adapter:
    """Base class for every adapter implementation."""

    #: Stable identifier, recorded on everything the adapter produces.
    name: str = "adapter"
    #: True for a mock. Propagated to stored rows and shown in the UI.
    synthetic: bool = False

    def health(self) -> AdapterHealth:
        raise NotImplementedError

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.name}>"


# ── Resolution ────────────────────────────────────────────────────────────


@lru_cache(maxsize=10)
def _load(path: str) -> Adapter:
    try:
        cls = import_string(path)
    except ImportError as exc:
        raise AdapterError(
            f"Could not import adapter {path!r}. Check the corresponding "
            f"setting; adapters are configured by dotted path so that a real "
            f"implementation can replace a mock without a code change."
        ) from exc
    return cls()


def feed_provider() -> Any:
    return _load(settings.FEED_PROVIDER)


def capture_provider() -> Any:
    return _load(settings.CAPTURE_PROVIDER)


def llm_provider() -> Any:
    return _load(settings.LLM_PROVIDER)


def mail_transport() -> Any:
    return _load(settings.MAIL_TRANSPORT)


def social_provider() -> Any:
    return _load(settings.SOCIAL_PROVIDER)


def all_adapters() -> dict[str, Any]:
    """Every configured adapter, for the health screen."""
    return {
        "feeds": feed_provider(),
        "capture": capture_provider(),
        "llm": llm_provider(),
        "mail": mail_transport(),
        "social": social_provider(),
    }


def reset_adapter_cache() -> None:
    """Drop resolved adapters. Used by tests that swap an implementation."""
    _load.cache_clear()


# ── Deterministic generation ──────────────────────────────────────────────


def seed_for(*parts: object) -> int:
    """A stable integer seed derived from the given parts.

    SHA-256 rather than ``hash()``: Python's string hash is salted per process
    (PYTHONHASHSEED), so a mock built on it would produce different data on
    every run, which defeats the point.
    """
    material = "\x1f".join(str(p) for p in (MOCK_EPOCH, *parts))
    digest = hashlib.sha256(material.encode()).digest()
    return int.from_bytes(digest[:8], "big")


def rng_for(*parts: object) -> random.Random:
    return random.Random(seed_for(*parts))


def pick(parts: tuple[object, ...], options: list[Any]) -> Any:
    return options[seed_for(*parts) % len(options)]


def stable_datetime(*parts: object, earliest: datetime, latest: datetime) -> datetime:
    """A reproducible timestamp inside a window."""
    span = max(int((latest - earliest).total_seconds()), 1)
    return earliest + timedelta(seconds=seed_for(*parts) % span)


@dataclass(slots=True)
class MockCallLog:
    """In-memory record of what a mock was asked to do.

    Tests assert against this instead of against side effects, which keeps a
    test of "the triage agent was invoked once for a critical finding" from
    needing to inspect the database.
    """

    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def record(self, operation: str, **kwargs: Any) -> None:
        self.calls.append((operation, kwargs))

    def count(self, operation: str) -> int:
        return sum(1 for name, _ in self.calls if name == operation)

    def clear(self) -> None:
        self.calls.clear()
