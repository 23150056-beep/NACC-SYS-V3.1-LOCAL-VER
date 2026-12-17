"""The server recovery key: the way back in for an ISA who forgot the password.

The ISA signs in with a password only (a mailed code never signs an
Administrator in), and only one Administrator can be active, so a forgotten
password had no way back. Whoever can set an environment variable on the server
can now start one: set ISA_RECOVERY_PASSWORD to a temporary value of 12 or more
characters and restart. Design:
docs/superpowers/specs/2026-12-16-isa-recovery-and-officer-emails-design.md.

Called from `manage.py boot_tasks` (the hosted start-up) and from
`manage.py recover_isa` (the local copy, which does not run boot_tasks). It
never raises: a recovery that cannot run must not take the server down.

Each value works once. Only an HMAC of it (keyed by SECRET_KEY) is kept, in
IsaRecoveryUse, so a variable left set cannot reset the ISA's new password at
every restart, and the table holds nothing that signs anybody in. An address or
name lockout lives in the per-process cache, so the restart that applies the
key clears it as well.
"""
import hashlib
import hmac
import os

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts import gmail
from accounts.lifecycle import USER_LIFECYCLE, is_active_for
from accounts.models import IsaRecoveryUse, Role, User
from activity.models import ActivityLog
from activity.services import log_activity

MIN_LENGTH = 12
PASSWORD_VAR = "ISA_RECOVERY_PASSWORD"
EMAIL_VAR = "ISA_RECOVERY_EMAIL"
LABEL = "Administrator password reset with the server recovery key"


def key_is_set():
    """Whether the variable is set on this server. Never the value."""
    return bool(os.environ.get(PASSWORD_VAR, ""))


def _digest(value):
    return hmac.new(settings.SECRET_KEY.encode(), f"isa-recovery:{value}".encode(),
                    hashlib.sha256).hexdigest()


def masked(address):
    """a***@domain: enough to see which account, not enough to copy it."""
    local, _, domain = (address or "").partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def _administrators():
    return User.objects.filter(role__role_name=Role.ADMINISTRATOR)


def _target(email):
    """(user, refusal sentence): who the key is for, or why nobody."""
    active = list(_administrators().filter(status=User.ACTIVE).order_by("id"))
    if email:
        key = gmail.email_key(email)
        named = _administrators().filter(Q(email_key=key) | Q(email__iexact=email)).first()
        if named is None:
            return None, f"{EMAIL_VAR} does not name an Administrator account"
        if active and named.pk not in {u.pk for u in active}:
            return None, (f"{EMAIL_VAR} names an Administrator who is not the active one; "
                          "nothing changed")
        return named, ""
    if len(active) == 1:
        return active[0], ""
    if not active:
        return None, (f"there is no active Administrator; set {EMAIL_VAR} to the "
                      "Administrator account to bring back")
    return None, f"more than one Administrator is active; set {EMAIL_VAR} to say which"


def recover_from_env(stdout, dry_run=False):
    """Apply the key if one is set. Prints to `stdout` (a callable that takes a
    string) when it does anything, and never raises. True only when a password
    was reset."""
    try:
        return _recover(stdout, dry_run)
    except Exception as error:  # a recovery must never stop the server starting
        stdout(f"==> ISA recovery: could not run ({type(error).__name__}); nothing changed")
        return False


def _recover(stdout, dry_run):
    value = os.environ.get(PASSWORD_VAR, "")
    if not value:
        return False
    if len(value) < MIN_LENGTH:
        stdout(f"==> ISA recovery: refused, {PASSWORD_VAR} must be at least "
               f"{MIN_LENGTH} characters; nothing changed")
        return False
    # The sign-in form trims what is typed, so a value with spaces at either
    # end could never be matched and would burn the key.
    if value != value.strip() or len(value.strip()) < MIN_LENGTH:
        stdout(f"==> ISA recovery: refused, {PASSWORD_VAR} must be at least "
               f"{MIN_LENGTH} characters with no spaces at either end; nothing changed")
        return False
    digest = _digest(value)
    if IsaRecoveryUse.objects.filter(digest=digest).exists():
        stdout(f"==> ISA recovery: already used; remove {PASSWORD_VAR}")
        return False
    user, why = _target(os.environ.get(EMAIL_VAR, "").strip())
    if user is None:
        stdout(f"==> ISA recovery: refused, {why}")
        return False
    if dry_run:
        stdout(f"==> ISA recovery: would reset the password for {masked(user.email)}")
        return False
    try:
        with transaction.atomic():
            IsaRecoveryUse.objects.create(digest=digest, used_at=timezone.now(), user=user)
            if user.status != User.ACTIVE:
                if not USER_LIFECYCLE.move(user, User.ACTIVE,
                                           extra={"is_active": is_active_for(User.ACTIVE)}):
                    raise RuntimeError("the account changed while it was being recovered")
            user.set_password(value)
            user.must_change_password = True
            user.save(update_fields=["password", "must_change_password"])
    except IntegrityError:
        stdout(f"==> ISA recovery: already used; remove {PASSWORD_VAR}")
        return False
    log_activity(None, ActivityLog.UPDATED, ActivityLog.SECURITY, entity_type="User",
                 entity_id=user.pk, entity_label=LABEL, kind=ActivityLog.KIND_RECOVERY)
    stdout(f"==> ISA recovery: password reset for {masked(user.email)}")
    return True
