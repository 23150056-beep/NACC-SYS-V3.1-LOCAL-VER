"""A password made inside NACC SYS, beside the emailed code (design note
2026-12-18-password-or-code-sign-in-design.md).

Signed-in, own account only, no id in any path. A password is optional for
everyone but the Administrator, whose account always signs in with one. The
proof asked for is any the account can give: its current password, a ticket
(handed out by a code sign-in, so "this person just read a code from this
inbox") or a code mailed on request, for somebody who forgot the current one.

Every write answers with a fresh session for the calling tab: changing the
hash ends every session minted under the old one, this tab's included.
"""
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError, transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from accounts import email_codes
from accounts.code_views import _posted, _session_for, read_password_ticket
from accounts.lockout import client_ip, clear_failures, is_locked
from accounts.lockout_log import locked_message, register_sign_in_failure
from accounts.models import EmailCode, Role
from activity.models import ActivityLog
from activity.services import log_activity
from children.notifications import send_password_notice

logger = logging.getLogger(__name__)

User = get_user_model()

ISA_KEEPS_PASSWORD = "The ISA's account always signs in with a password."
CODE_SENT = ("A code is on its way to your Gmail address. "
             "Check your inbox (and Spam).")
WRONG_CURRENT = "Current password is incorrect."
NEED_CURRENT = "Enter your current password."
NEED_CODE = "Enter the code we emailed you."
BAD_TICKET = "This confirmation has expired. Ask for a new code."
MISMATCH = "The two passwords do not match."

_WORDS = {
    "made": "made a password",
    "changed": "changed their password",
    "removed": "removed their password",
}


def _is_admin(user):
    return bool(user.role_id and user.role.role_name == Role.ADMINISTRATOR)


def _text(value):
    return value if isinstance(value, str) else ""


def _is_current(user, typed):
    """As typed, or trimmed the way the sign-in box trims it."""
    return user.check_password(typed) or (
        typed != typed.strip() and user.check_password(typed.strip()))


def _lock_name(user):
    return user.email_key or user.email.lower()


def lock_refusal(user, request):
    """The 429 for an account locked from this address, or None."""
    locked, retry_after = is_locked(_lock_name(user), client_ip(request))
    if locked:
        return Response({"detail": locked_message(retry_after)},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    return None


def count_wrong_password(user, request):
    register_sign_in_failure(_lock_name(user), client_ip(request))


def record_change(user, what, request):
    """What follows every committed password write: the lock lifted, the audit
    line and the notice."""
    clear_failures(_lock_name(user), client_ip(request))
    log_activity(user, ActivityLog.UPDATED, ActivityLog.SECURITY,
                 entity_type="User", entity_id=user.pk,
                 entity_label=f"{user.fullname or user.email} - {_WORDS[what]}",
                 kind=ActivityLog.KIND_PASSWORD)
    send_password_notice(user, what)


def _done(user, what, request):
    record_change(user, what, request)
    return Response(_session_for(user), status=status.HTTP_200_OK)


class MyPasswordView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def get(self, request):
        user = request.user
        has = user.has_usable_password()
        return Response({"has_password": has,
                         "can_remove": has and not _is_admin(user),
                         "needs": "current" if has else "code"})

    def _wrong(self, user, request, field, message):
        count_wrong_password(user, request)
        return Response({field: [message]}, status=status.HTTP_400_BAD_REQUEST)

    def post(self, request):
        user = request.user
        new, confirm = _posted(request, "new_password"), _posted(request, "confirm")
        current = _posted(request, "current_password")
        ticket, code = _posted(request, "ticket"), _posted(request, "code")

        # The new password is judged first: a code is burned by one guess, and
        # a weak password must not cost the person theirs.
        if not _text(new):
            return Response({"new_password": ["Enter a new password."]},
                            status=status.HTTP_400_BAD_REQUEST)
        if new != confirm:
            return Response({"confirm": [MISMATCH]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new, user)
        except DjangoValidationError as exc:
            return Response({"new_password": list(exc.messages)},
                            status=status.HTTP_400_BAD_REQUEST)

        has = user.has_usable_password()
        same = Response(
            {"new_password": ["New password must be different from the "
                              "current password."]},
            status=status.HTTP_400_BAD_REQUEST)
        if ticket not in (None, ""):
            ticket_user = read_password_ticket(ticket)
            if ticket_user is None or ticket_user.pk != user.pk:
                return Response({"ticket": [BAD_TICKET]},
                                status=status.HTTP_400_BAD_REQUEST)
            if has and user.check_password(new):
                return same
            what = "changed" if has else "made"
        elif code not in (None, "") or not has:
            if _is_admin(user) and not has:
                return Response({"detail": ISA_KEEPS_PASSWORD},
                                status=status.HTTP_400_BAD_REQUEST)
            if not _text(code):
                return Response({"code": [NEED_CODE]}, status=status.HTTP_400_BAD_REQUEST)
            unchanged = False
            try:
                with transaction.atomic():
                    ok = email_codes.check(_lock_name(user), EmailCode.PASSWORD, code)
                    # Asked only after a right code, or a wrong one would
                    # answer "is this the current password?" with no lock. The
                    # rollback gives the code back.
                    if ok and has and user.check_password(new):
                        unchanged = True
                        transaction.set_rollback(True)
            except DatabaseError:
                logger.exception("Could not check a password code")
                ok = False
            if not ok:
                return self._wrong(user, request, "code", email_codes.REFUSAL)
            if unchanged:
                return same
            what = "changed" if has else "made"
        else:
            # The lock guards the guessable proof only: whoever can read the
            # inbox or holds a ticket is not the one being kept out.
            refused = lock_refusal(user, request)
            if refused is not None:
                return refused
            if not _text(current):
                return Response({"current_password": [NEED_CURRENT]},
                                status=status.HTTP_400_BAD_REQUEST)
            if not _is_current(user, current):
                return self._wrong(user, request, "current_password", WRONG_CURRENT)
            if user.check_password(new):
                return same
            what = "changed"

        with transaction.atomic():
            locked_user = (User.objects.select_for_update(of=("self",))
                           .select_related("role").get(pk=user.pk))
            locked_user.set_password(new)
            locked_user.must_change_password = False
            locked_user.save(update_fields=["password", "must_change_password",
                                            "updated_at"])
        return _done(locked_user, what, request)

    def delete(self, request):
        user = request.user
        if _is_admin(user):
            return Response({"detail": ISA_KEEPS_PASSWORD},
                            status=status.HTTP_400_BAD_REQUEST)
        refused = lock_refusal(user, request)
        if refused is not None:
            return refused
        if not user.has_usable_password():
            return Response({"detail": "There is no password to remove."},
                            status=status.HTTP_400_BAD_REQUEST)
        current = _posted(request, "current_password")
        if not _text(current):
            return Response({"current_password": [NEED_CURRENT]},
                            status=status.HTTP_400_BAD_REQUEST)
        if not _is_current(user, current):
            return self._wrong(user, request, "current_password", WRONG_CURRENT)
        with transaction.atomic():
            locked_user = (User.objects.select_for_update(of=("self",))
                           .select_related("role").get(pk=user.pk))
            locked_user.set_unusable_password()
            locked_user.must_change_password = False
            locked_user.save(update_fields=["password", "must_change_password",
                                            "updated_at"])
        return _done(locked_user, "removed", request)


class MyPasswordCodeView(generics.GenericAPIView):
    """Mail the caller a code to confirm they may set a password. Always 202
    for anyone it can serve; an Administrator with no password is told the
    account keeps one."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def post(self, request):
        user = request.user
        if _is_admin(user) and not user.has_usable_password():
            return Response({"detail": ISA_KEEPS_PASSWORD},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            email_codes.issue(user.email, _lock_name(user), EmailCode.PASSWORD,
                              background=True)
        except DatabaseError:
            logger.exception("Could not send a password code")
        return Response({"detail": CODE_SENT}, status=status.HTTP_202_ACCEPTED)
