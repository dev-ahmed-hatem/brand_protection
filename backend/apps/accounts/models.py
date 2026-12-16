"""Users, second factors and tracked sessions.

One user model covers operator staff and tenant portal users, distinguished by
``scope``; ``tenant`` is null exactly when ``scope`` is ``operator``
(FR-ADM-09). That is a constraint in the database rather than a convention,
because the alternative — an operator row that happens to carry a tenant id —
would make the principal resolution in the middleware silently wrong.

The model deliberately does *not* subclass ``PermissionsMixin``. Django's
per-object permission bits would be a second, parallel authorisation system
alongside the role matrix in ``permissions.py``, and two systems means one of
them is eventually out of date. Roles are the only source of truth; the Django
admin is gated on ``is_staff`` plus role.
"""

from __future__ import annotations

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.enums import Locale, Role
from apps.common.models import TimestampedModel, UUIDModel


class UserStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    INVITED = "invited", _("Invited")
    SUSPENDED = "suspended", _("Suspended")


class MfaMethod(models.TextChoices):
    TOTP = "totp", _("Authenticator app")
    WEBAUTHN = "webauthn", _("Security key")


class UserManager(BaseUserManager):
    """Manager for a model keyed on email rather than a username."""

    use_in_migrations = True

    def create_user(
        self, email: str, password: str | None = None, **extra: object
    ) -> User:
        if not email:
            raise ValueError("A user must have an email address")
        user = self.model(email=self.normalize_email(email), **extra)  # type: ignore[arg-type]
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str, **extra: object) -> User:
        extra.setdefault("role", Role.SUPER_ADMIN)
        extra.setdefault("scope", "operator")
        extra.setdefault("is_staff", True)
        extra.setdefault("status", UserStatus.ACTIVE)
        if extra.get("role") != Role.SUPER_ADMIN:
            raise ValueError("A superuser must hold the super_admin role")
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, UUIDModel, TimestampedModel):
    email = models.EmailField(unique=True, max_length=254)
    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)

    role = models.CharField(max_length=20, choices=Role.choices)
    scope = models.CharField(
        max_length=10,
        choices=[("operator", _("Operator")), ("tenant", _("Tenant"))],
        default="operator",
    )
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="users",
    )

    status = models.CharField(
        max_length=12, choices=UserStatus.choices, default=UserStatus.INVITED
    )
    is_staff = models.BooleanField(
        default=False,
        help_text=_(
            "Access to the Django admin back office. Restricted to super_admin "
            "and operator_admin, and never granted to a tenant user."
        ),
    )

    mfa_enrolled = models.BooleanField(default=False)
    last_sign_in_at = models.DateTimeField(null=True, blank=True)
    #: When the password was last set, by any route — invitation accept,
    #: self-service reset, or a deliberate change. Null for an account that
    #: has never had a usable password (an invitation not yet accepted),
    #: and for rows written before this field existed, which is why the
    #: profile screen has to be able to say "not recorded".
    password_changed_at = models.DateTimeField(null=True, blank=True)
    locale = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)
    timezone = models.CharField(max_length=64, default="Asia/Riyadh")

    #: Bumped whenever the role changes, so sessions minted under the old role
    #: can be rejected (PlatformSettings.session.invalidateOnRoleChange).
    role_epoch = models.PositiveIntegerField(default=1)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name", "role"]

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["scope", "role"]),
            models.Index(fields=["tenant", "status"]),
        ]
        constraints = [
            # FR-ADM-09: the two halves of the scope/tenant pairing must agree.
            models.CheckConstraint(
                condition=models.Q(scope="operator", tenant__isnull=True)
                | models.Q(scope="tenant", tenant__isnull=False),
                name="user_tenant_matches_scope",
            ),
            models.CheckConstraint(
                condition=~models.Q(scope="tenant", is_staff=True),
                name="tenant_user_never_staff",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} <{self.email}>"

    def set_password(self, raw_password: str | None) -> None:
        """Record when the password was set, on every route that sets one.

        Overridden rather than stamped at each call site because there are four
        of them — the manager, invitation acceptance, self-service reset and a
        deliberate change — and a fifth is exactly the kind of thing a later
        feature adds without remembering. Callers that pass ``update_fields``
        still have to name the column; the tests cover each of those paths.

        ``set_unusable_password`` does not come through here (Django assigns the
        hash directly), which is correct: an invited account with no usable
        password has never had one set.
        """
        super().set_password(raw_password)
        if raw_password is not None:
            from django.utils import timezone

            self.password_changed_at = timezone.now()

    def get_full_name(self) -> str:
        return self.name

    def get_short_name(self) -> str:
        return self.name.split(" ")[0] if self.name else self.email

    @property
    def initials(self) -> str:
        parts = [p for p in self.name.split() if p]
        if not parts:
            return self.email[:2].upper()
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    @property
    def is_active(self) -> bool:
        """Django checks this on authentication; an invited user cannot sign in."""
        return self.status == UserStatus.ACTIVE

    @property
    def mfa_method(self) -> str | None:
        device = self.mfa_devices.filter(is_primary=True).first()
        return device.method if device else None

    @property
    def is_operator(self) -> bool:
        return self.scope == "operator"

    # Django admin compatibility without PermissionsMixin. The admin is an
    # internal tool for configuration, gated on role, never a product surface.
    @property
    def is_superuser(self) -> bool:
        return self.role == Role.SUPER_ADMIN

    def has_perm(self, perm: str, obj: object = None) -> bool:
        return self.is_staff and self.role in {Role.SUPER_ADMIN, Role.OPERATOR_ADMIN}

    def has_module_perms(self, app_label: str) -> bool:
        return self.has_perm(f"{app_label}")


class MfaDevice(UUIDModel):
    """A registered second factor.

    The TOTP secret is encrypted at rest under the master key. It is not
    tenant-keyed, because a user is not necessarily tenant-scoped and because
    crypto-shredding a tenant should not lock an operator analyst out of their
    own authenticator.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="mfa_devices")
    label = models.CharField(max_length=80)
    method = models.CharField(max_length=10, choices=MfaMethod.choices)
    secret_encrypted = models.TextField(blank=True)
    credential_id = models.CharField(max_length=255, blank=True)
    is_primary = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    added_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_primary", "added_at"]

    def __str__(self) -> str:
        return f"{self.label} ({self.method})"

    @property
    def confirmed(self) -> bool:
        return self.confirmed_at is not None


class RecoveryCode(UUIDModel):
    """Single-use backup code.

    Stored as a keyed hash, so the table does not hand an attacker a working
    bypass of the second factor.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_fingerprint = models.CharField(max_length=64, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]


class UserSession(UUIDModel):
    """A tracked session, so a user can see and revoke their own (NFR-SEC-05).

    Keyed by a hash of the Django session key rather than the key itself: the
    session key is a bearer credential, and a table of live ones would be a
    session-hijacking kit sitting next to the data it protects.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    session_key_fingerprint = models.CharField(max_length=64, unique=True)
    device = models.CharField(max_length=120, blank=True)
    browser = models.CharField(max_length=120, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    location = models.CharField(max_length=120, blank=True)
    location_ar = models.CharField(max_length=120, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    last_seen_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-last_seen_at"]
        indexes = [models.Index(fields=["user", "-last_seen_at"])]

    @property
    def active(self) -> bool:
        return self.revoked_at is None

    def __str__(self) -> str:
        return f"{self.user.email} on {self.browser or 'unknown'}"


class LoginAttempt(UUIDModel):
    """Every authentication attempt, successful or not.

    Feeds both the audit trail and the throttle. Kept as its own narrow table
    rather than read back out of the audit log, because the throttle queries
    it on every sign-in and the audit log is append-only and partitioned for
    different access patterns.
    """

    email = models.CharField(max_length=254, db_index=True)
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="login_attempts"
    )
    succeeded = models.BooleanField(default=False)
    #: Where it stopped: password, mfa, suspended, unknown_user, throttled.
    stage = models.CharField(max_length=20, default="password")
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-at"]
        indexes = [models.Index(fields=["email", "-at"])]


class PasswordResetToken(UUIDModel):
    """Password reset, stored as a fingerprint with a short expiry."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reset_tokens")
    token_fingerprint = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def spent(self) -> bool:
        return self.used_at is not None or self.expires_at <= timezone.now()


class Registration(UUIDModel):
    """A self-service sign-up that has not yet been verified (FR-TEN-07).

    Deliberately **not** a ``User``. An unverified registration is a claim that
    somebody controls an address, and creating an account from it would mean
    anybody could occupy an email address they do not own — permanently, since
    the real owner could then never register it. So the claim is held here, the
    account and the tenant are created when the claim is proved, and an
    unverified row expiring is the whole of the clean-up.

    The password is stored as a hash from the moment it arrives, using the same
    hasher as a real account: a registration table holding plaintext for a day
    would be a worse place to keep a password than the user table, and people
    reuse them.

    Why the organisation details live here rather than being asked for after
    verification: a client who has typed their company name and domain is
    invested, and asking again after a round trip through email is where
    sign-ups are abandoned. The values are theirs to state — nothing here is
    trusted beyond what an operator would accept from a form.
    """

    email = models.EmailField(max_length=254, db_index=True)
    name = models.CharField(max_length=160)
    password_hash = models.CharField(max_length=256)

    #: What they say their organisation is. Becomes the tenant on verification.
    organisation = models.CharField(max_length=160)
    organisation_ar = models.CharField(max_length=160, blank=True)
    sector = models.CharField(max_length=80, blank=True)
    #: The domain they want monitored. Registered as their first asset, which
    #: is the point of the whole flow: a client signs up to watch a domain.
    primary_domain = models.CharField(max_length=253, blank=True)
    locale = models.CharField(max_length=2, choices=Locale.choices, default=Locale.EN)

    token_fingerprint = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)
    #: How many verification emails have gone out for this registration.
    #: Resending is rate-limited on it, because the endpoint is unauthenticated
    #: and would otherwise be a way to have us mail somebody repeatedly.
    sends = models.PositiveSmallIntegerField(default=1)
    #: The tenant created when this was verified. Kept so a second verification
    #: of the same token is idempotent rather than a second tenant.
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registrations",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["email", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.email} ({self.organisation})"

    @property
    def spent(self) -> bool:
        return self.verified_at is not None or self.expires_at <= timezone.now()


class Invitation(UUIDModel):
    """An invited user who has not yet set a password.

    Carries the role and tenant the inviter chose, so accepting an invitation
    cannot be used to self-assign a role: the values are fixed at invite time
    by someone who was authorised to set them.
    """

    email = models.EmailField(max_length=254)
    name = models.CharField(max_length=160)
    name_ar = models.CharField(max_length=160, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices)
    scope = models.CharField(max_length=10, default="operator")
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="invitations",
    )
    token_fingerprint = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="invitations_sent"
    )
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def spent(self) -> bool:
        return self.accepted_at is not None or self.expires_at <= timezone.now()
