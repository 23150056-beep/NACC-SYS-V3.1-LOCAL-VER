"""Tidying what the Gmail sign-up leaves behind.

Two things pile up with nobody to remove them: codes nobody typed back, and
accounts created by confirming an address that never finished set-up. Neither
holds anything worth keeping.

* An `EmailCode` row older than a day past its expiry.
* A SETUP account (no role, no password, nothing it could have done) created
  more than a week ago. Deleting it frees the address to sign up again, which is
  the point: it was never archived by anybody. One that something still points
  at is skipped, not forced.

Run lazily at most hourly per process (`prune_if_due`, from the sign-up and
code-request doors, the way assistant/retention.py does it) and by hand with
`manage.py prune_signups [--dry-run]`.
"""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from accounts.models import EmailCode, User

logger = logging.getLogger(__name__)

# No shorter than the longest send window (a day, for an Administrator's reset
# codes): the row holds the count.
CODE_KEEP = timedelta(days=1)
SETUP_KEEP = timedelta(days=7)
EVERY = timedelta(hours=1)


def prune(now=None, *, dry_run=False):
    """Returns {"codes": n, "setup_accounts": n}; with `dry_run` only counts."""
    now = now or timezone.now()
    codes = EmailCode.objects.filter(expires_at__lt=now - CODE_KEEP)
    stale = User.objects.filter(status=User.SETUP, created_at__lt=now - SETUP_KEEP)
    if dry_run:
        return {"codes": codes.count(), "setup_accounts": stale.count()}
    removed_codes = codes.delete()[0]
    # A code row that was never used and is older than the keep time has no
    # expiry worth reading (a send that failed leaves expires_at as it was).
    removed_codes += EmailCode.objects.filter(
        expires_at__isnull=True, created_at__lt=now - CODE_KEEP).delete()[0]
    removed_accounts = 0
    for user in stale:
        try:
            with transaction.atomic():
                user.delete()
            removed_accounts += 1
        except ProtectedError:
            logger.info("Set-up account %s is referenced and was left", user.pk)
    return {"codes": removed_codes, "setup_accounts": removed_accounts}


_lock = threading.Lock()
_last_run = None


def prune_if_due(now=None):
    """prune(), at most once an hour per process, and never a reason for a
    request to fail. Returns whether it ran. Off under the test runner
    (SIGNUP_PRUNE_ON_REQUEST), where it would delete rows another test is about
    to read; its own tests switch it on."""
    global _last_run
    if not getattr(settings, "SIGNUP_PRUNE_ON_REQUEST", True):
        return False
    now = now or timezone.now()
    with _lock:
        if _last_run is not None and timedelta(0) <= now - _last_run < EVERY:
            return False
        _last_run = now
    try:
        prune(now)
    except Exception:                                        # noqa: BLE001
        logger.exception("Pruning the sign-up leftovers failed")
    return True
