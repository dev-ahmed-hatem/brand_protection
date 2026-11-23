"""Envelope encryption, hashing and signing.

DEV-01 records the deviation: secrets live in environment variables rather
than a managed vault, with application-layer envelope encryption as the
compensating control. The shape is a single master key wrapping one data
encryption key per tenant, so destroying a tenant key renders that tenant's
encrypted data unreadable — the crypto-shredding mechanism behind FR-FDB-08.

Nothing here is a key-management system. It is the minimum that makes
crypto-shredding a real operation rather than a claim, and the master key
remains exactly as well protected as the host environment.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


class KeyUnavailable(RuntimeError):
    """The key needed to read or write this value is not available."""


class TenantKeyDestroyed(KeyUnavailable):
    """The tenant data encryption key has been destroyed (FR-FDB-08).

    Raised rather than returning ciphertext, so a crypto-shredded tenant
    reads as an explicit, loggable condition instead of as corrupt data.
    """


@lru_cache(maxsize=1)
def _master_fernet() -> Fernet:
    raw = settings.MASTER_ENCRYPTION_KEY
    if not raw:
        raise KeyUnavailable(
            "MASTER_ENCRYPTION_KEY is not set; per-tenant data encryption "
            "keys cannot be wrapped or unwrapped"
        )
    return Fernet(raw.encode() if isinstance(raw, str) else raw)


def generate_dek() -> bytes:
    """A fresh data encryption key, in Fernet's url-safe base64 form."""
    return Fernet.generate_key()


def wrap_dek(dek: bytes) -> str:
    """Encrypt a tenant DEK under the master key for storage at rest."""
    return _master_fernet().encrypt(dek).decode()


def unwrap_dek(wrapped: str) -> bytes:
    try:
        return _master_fernet().decrypt(wrapped.encode())
    except InvalidToken as exc:
        raise KeyUnavailable(
            "Stored tenant key could not be unwrapped with the current master "
            "key. Either the master key has been rotated without re-wrapping, "
            "or this ciphertext belongs to a different deployment."
        ) from exc


def encrypt_with_dek(dek: bytes, plaintext: str | bytes) -> str:
    data = plaintext.encode() if isinstance(plaintext, str) else plaintext
    return Fernet(dek).encrypt(data).decode()


def decrypt_with_dek(dek: bytes, ciphertext: str) -> bytes:
    try:
        return Fernet(dek).decrypt(ciphertext.encode())
    except InvalidToken as exc:
        raise KeyUnavailable("Value could not be decrypted with this key") from exc


def encrypt_with_master(plaintext: str) -> str:
    """For values not scoped to a tenant, such as a user MFA secret."""
    return _master_fernet().encrypt(plaintext.encode()).decode()


def decrypt_with_master(ciphertext: str) -> str:
    try:
        return _master_fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise KeyUnavailable("Value could not be decrypted with the master key") from exc


# ── Hashing and chaining ──────────────────────────────────────────────────


def sha256_hex(data: bytes | str) -> str:
    raw = data.encode() if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def chain_hash(prev_hash: str | None, payload: str) -> str:
    """One link of a hash chain.

    Used by both the audit trail (FR-AUD-04) and the evidence store
    (FR-CAP-03). Including the predecessor is what makes a deletion from the
    middle detectable: every subsequent hash stops verifying.

    The separator is a NUL byte, which cannot occur in either input, so no
    payload can be crafted to imitate a different (prev, payload) pair.
    """
    return sha256_hex(f"{prev_hash or ''}\x00{payload}".encode())


GENESIS_HASH = "0" * 64


# ── Tokens and signatures ─────────────────────────────────────────────────


def new_token(nbytes: int = 32) -> str:
    """A url-safe random token, for API keys, invites and decision links."""
    return secrets.token_urlsafe(nbytes)


def token_fingerprint(token: str) -> str:
    """A lookup-safe hash of a secret.

    Secrets are stored hashed, never in plaintext, so the database alone does
    not yield a working API key. Keyed with the Django secret so a stolen
    table cannot be attacked with a precomputed rainbow table.
    """
    return hmac.new(
        settings.SECRET_KEY.encode(), token.encode(), hashlib.sha256
    ).hexdigest()


def sign_payload(payload: str, *, purpose: str) -> str:
    """An HMAC over a payload, domain-separated by purpose.

    The purpose prevents a signature minted for one use — an escalation
    decision link, say — being replayed as another, which is the usual way a
    signed-link scheme fails.
    """
    return hmac.new(
        settings.SECRET_KEY.encode(), f"{purpose}\x00{payload}".encode(), hashlib.sha256
    ).hexdigest()


def verify_signature(payload: str, signature: str, *, purpose: str) -> bool:
    return hmac.compare_digest(sign_payload(payload, purpose=purpose), signature)


def webhook_signature(secret: str, timestamp: str, body: bytes) -> str:
    """Signature for an outbound webhook (FR-API-05).

    The timestamp is inside the signed material, so a captured delivery
    cannot be replayed indefinitely; receivers reject a stale timestamp.
    """
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")
