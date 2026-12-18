"""Counting a failed sign-in and writing the audit line a lockout earns.

Shared by the password door (`LoginView`) and the emailed-code door
(accounts/code_views.py), so both count against the same locks and write the
same lines: the ISA's console picks a lockout out by the exact way it is written
(accounts/admin_overview.py), and a second writer with its own wording would be
invisible to it.
"""
from accounts.lockout import ADDRESS_LOCK_LABEL, readable_sign_in_name, register_failure
from activity.models import ActivityLog
from activity.services import log_activity


def register_sign_in_failure(email, ip, name=None):
    """Record one failed attempt; returns what `register_failure` does.

    `email` keys the lock; `name`, when given, is what the audit line shows
    (the address as typed), so the ISA can find the person in Users."""
    locked, retry_after, engaged = register_failure(email, ip)
    # No authenticated actor caused either line — the system locked the
    # account or the address out. log_activity accepts actor=None (logged
    # as "System"), so there's no need to look up the user.
    if "account" in engaged:
        # The name goes in only if it is an email address: what was typed
        # may be a password, and this line is read by the ISA.
        log_activity(
            None, ActivityLog.UPDATED, ActivityLog.SECURITY,
            entity_type="User",
            entity_label=(f"Login locked for {readable_sign_in_name(name or email)} "
                          f"after repeated failures"))
    if "address" in engaged:
        # Every sign-in from this address is refused from here on, the
        # ISA's included. It is a different thing from one account being
        # locked, so it is a different line: it names nobody and nothing
        # typed, because the lock is not about any one name.
        log_activity(
            None, ActivityLog.UPDATED, ActivityLog.SECURITY,
            entity_type="User", entity_label=ADDRESS_LOCK_LABEL)
    return locked, retry_after, engaged


def locked_message(retry_after):
    minutes = (retry_after + 59) // 60  # round up to whole minutes
    return f"Too many failed login attempts. Try again in {minutes} minute(s)."
