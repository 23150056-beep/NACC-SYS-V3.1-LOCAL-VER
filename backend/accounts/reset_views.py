"""A forgotten password (design note
2026-12-24-forgot-password-rebuild-design.md).

Three open doors and no session anywhere: ask for a code, trade it for a
ticket, save a new password with the ticket. No token is ever answered; the page
signs in through the password door afterwards, so a code still never signs an
Administrator in. None of them is refused while sign-in is locked, because
whoever has just forgotten a password is the one who locked it.
"""
import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError, connection, transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from accounts import email_codes, gmail, signup_cleanup, signup_limit
from accounts.code_views import (
    _posted, can_reset, read_reset_ticket, sign_reset_ticket,
)
from accounts.lockout import client_ip, clear_failures
from accounts.models import EmailCode, Role
from activity.models import ActivityLog
from activity.services import log_activity
from children.notifications import send_password_notice

logger = logging.getLogger(__name__)

User = get_user_model()

RESET_SENT = ("If this address has a NACC SYS account, a reset code is on its "
              "way. Check your inbox (and Spam).")
RESET_EXPIRED = "This reset has expired. Ask for a new code."
RESET_DONE = "Your password has been reset. Sign in with it."
SAME_AS_OLD = "That is already your password. Sign in with it, or choose another."


def _account(key):
    if not key:
        return None
    return User.objects.select_related("role").filter(email_key=key).first()


def _mail_reset_code(key):
    """Mail a code if the address has an account that may reset."""
    try:
        user = _account(key)
        if can_reset(user):
            # The one account that runs the system gets fewer: five per
            # 24-hour window.
            admin = user.role.role_name == Role.ADMINISTRATOR
            email_codes.issue(user.email, key, EmailCode.RESET,
                              window=timedelta(hours=24 if admin else 1))
        elif user is None:
            logger.info("Reset code for %s not mailed: no account", key)
        elif user.status == User.SETUP:
            logger.info("Reset code for %s not mailed: set-up is not finished", key)
        elif user.status == User.ARCHIVED:
            logger.info("Reset code for %s not mailed: the account is archived", key)
        elif user.status == User.PENDING:
            logger.info("Reset code for %s not mailed: the account is pending", key)
        else:
            logger.info("Reset code for %s not mailed: the account has no usable role",
                        key)
    except DatabaseError:
        logger.exception("Could not send a reset code")


def _mail_in_thread(key):
    try:
        _mail_reset_code(key)
    finally:
        # The thread has its own connection; nothing else closes it.
        connection.close()


def _field(name, message):
    return Response({name: [message]}, status=status.HTTP_400_BAD_REQUEST)


class _OpenView(generics.GenericAPIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None


class ForgotPasswordView(_OpenView):
    """Ask for a reset code. Always 202 with one sentence, so it cannot be used
    to ask who has an account."""

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.email_key(typed) if isinstance(typed, str) else None
        ip = client_ip(request)
        try:
            signup_cleanup.prune_if_due()
            if signup_limit.resend_is_throttled(ip):
                logger.info("Reset code for %s not mailed: too many requests from this IP",
                            key)
            else:
                signup_limit.register_resend(ip)
                # Look-up and send both off the request, or an address with an
                # account would answer slower than one without.
                if getattr(settings, "EMAIL_CODE_SEND_IN_BACKGROUND", True):
                    threading.Thread(target=_mail_in_thread, args=(key,),
                                     daemon=True).start()
                else:
                    _mail_reset_code(key)
        except DatabaseError:
            logger.exception("Could not send a reset code")
        return Response({"detail": RESET_SENT}, status=status.HTTP_202_ACCEPTED)


class ForgotPasswordVerifyView(_OpenView):
    """Trade the mailed code for a reset ticket. One refusal for every failure.

    A wrong code is not counted toward the sign-in lockout: the code burns
    after five guesses and only five are mailed an hour."""

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.email_key(typed) if isinstance(typed, str) else None
        ip = client_ip(request)
        refused = Response({"detail": email_codes.REFUSAL},
                           status=status.HTTP_400_BAD_REQUEST)
        if key is None or signup_limit.confirm_is_throttled(ip):
            return refused
        try:
            user = _account(key)
            ok = can_reset(user) and email_codes.check(
                key, EmailCode.RESET, _posted(request, "code"))
        except DatabaseError:
            logger.exception("Could not check a reset code")
            return refused
        if not ok:
            signup_limit.register_confirm_failure(ip)
            return refused
        return Response({"reset_ticket": sign_reset_ticket(user)},
                        status=status.HTTP_200_OK)


class ResetPasswordView(_OpenView):
    """Save a new password against a reset ticket. A refused password leaves the
    ticket alive; a saved one kills it, because the hash it names has moved."""

    def post(self, request):
        ticket = _posted(request, "reset_ticket")
        new, confirm = _posted(request, "new_password"), _posted(request, "confirm")
        try:
            user = read_reset_ticket(ticket)
            if user is None:
                return _field("reset_ticket", RESET_EXPIRED)
            if not isinstance(new, str) or not new:
                return _field("new_password", "Enter a new password.")
            if new != confirm:
                return _field("confirm", "The two passwords do not match.")
            try:
                validate_password(new, user)
            except DjangoValidationError as exc:
                return Response({"new_password": list(exc.messages)},
                                status=status.HTTP_400_BAD_REQUEST)
            if user.check_password(new):
                return _field("new_password", SAME_AS_OLD)
            with transaction.atomic():
                # Read again with the row held: two submissions of one ticket
                # finish once.
                user = read_reset_ticket(ticket, lock=True)
                if user is None:
                    return _field("reset_ticket", RESET_EXPIRED)
                user.set_password(new)
                user.must_change_password = False
                user.save(update_fields=["password", "must_change_password",
                                         "updated_at"])
        except DatabaseError:
            logger.exception("Could not reset a password")
            return _field("reset_ticket", RESET_EXPIRED)
        # The lock LoginView would apply to this inbox from this address.
        clear_failures(gmail.email_key(user.email), client_ip(request))
        log_activity(user, ActivityLog.UPDATED, ActivityLog.SECURITY,
                     entity_type="User", entity_id=user.pk,
                     entity_label=f"{user.fullname or user.email} - "
                                  "reset their password with an emailed code",
                     kind=ActivityLog.KIND_PASSWORD)
        send_password_notice(user, "reset")
        return Response({"detail": RESET_DONE, "email": user.email},
                        status=status.HTTP_200_OK)
