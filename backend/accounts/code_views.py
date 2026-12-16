"""Signing up and signing in with a code mailed to a Gmail address
(design note 2026-12-16-gmail-code-sign-in-design.md).

Five open endpoints, one idea: whoever can read the mail for an address may
make an account for it and sign in to it. What stops that being a free-for-all
is that the address must be a real Gmail one (the code goes to it), a person
reaches nothing until they have chosen a role and filled in their details, and
a psychologist is not offered cases until the ISA has checked the licence.

Every door answers the same whether or not an account exists: a start for a
taken address, a request for an address with no account and a wrong code all
read alike from outside, so none of them is a way to ask who works at the
agency. The only answer that names a fact is "not a Gmail address", which is
about the shape of what was typed.

No token is ever issued to a SETUP account. A roleless account is refused by
accounts/authentication.py on purpose and stays refused; the set-up ticket is a
signed note that says "this person proved the address", good for finishing
set-up and nothing else.
"""
import logging
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.core import signing
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from accounts import email_codes, gmail, licence, signup_cleanup, signup_limit
from accounts.lockout import client_ip, clear_failures, is_locked
from accounts.lockout_log import locked_message, register_sign_in_failure
from accounts.models import EmailCode, Role, UserProfile
from accounts.names import refuse_unreadable
from accounts.phone import InvalidPhilippineMobile, normalise_ph_mobile
from accounts.serializers import LoginSerializer, UserSerializer
from activity.models import ActivityLog
from activity.services import log_activity
from rest_framework import serializers

logger = logging.getLogger(__name__)

User = get_user_model()

SIGNUP_SENT = ("If that address can be registered, a code is on its way to it. "
               "Check your inbox (and Spam).")
SIGNUP_DONE = "Account created. Sign in to finish setting up."
CODE_SENT = "If that address has an account, a sign-in code is on its way to it."
SETUP_EXPIRED = "This set-up link has expired. Sign in again to get a new code."

TICKET_SALT = "accounts.setup"
TICKET_MAX_AGE = 30 * 60

# Who a code can sign in: an account that exists and is not an administrator.
# The ISA keeps the password door, so a mail outage cannot lock out the one
# person who would fix it.
_CODE_STATUSES = (User.ACTIVE, User.SETUP)
SETUP_ROLES = (Role.STAFF, Role.PSYCHOLOGIST)


def _posted(request, name):
    """One field of a body that anyone on the internet may have sent: a JSON
    list or a bare string has no .get(), and would otherwise be a 500."""
    data = request.data
    return data.get(name) if hasattr(data, "get") else None


def _signin_user(key):
    """The account a sign-in code may be issued for, or None."""
    if not key:
        return None
    user = (User.objects.select_related("role").filter(email_key=key).first())
    if (user is None or user.status not in _CODE_STATUSES
            or (user.role_id and user.role.role_name == Role.ADMINISTRATOR)):
        return None
    return user


def _sign_ticket(user):
    return signing.TimestampSigner(salt=TICKET_SALT).sign(
        f"{user.pk}:{user.get_session_auth_hash()}")


def _read_ticket(ticket):
    """The SETUP account a ticket was issued for, or None. Bad signature, old
    age, a changed password hash, or an account that is no longer SETUP all
    read the same."""
    if not isinstance(ticket, str) or not ticket:
        return None
    try:
        raw = signing.TimestampSigner(salt=TICKET_SALT).unsign(
            ticket, max_age=TICKET_MAX_AGE)
        pk, _, claimed = raw.partition(":")
        user = User.objects.select_related("role").filter(
            pk=int(pk), status=User.SETUP).first()
    except (signing.BadSignature, ValueError):
        return None
    if user is None or claimed != user.get_session_auth_hash():
        return None
    return user


def _session_for(user):
    """{refresh, access, user} exactly as LoginView returns it: the token comes
    from LoginSerializer.get_token, so the role claim and the `pwd` binding are
    the same whichever door minted it."""
    refresh = LoginSerializer.get_token(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token),
            "user": UserSerializer(user).data}


class SignupStartView(generics.GenericAPIView):
    """Ask for a sign-up code for a Gmail address.

    Answers 202 with one fixed sentence whatever happens behind it: a free
    address gets a code; a taken, archived or pending one gets nothing and the
    caller cannot tell. The refusal for a non-Gmail address is the one
    exception, and it is about what was typed, not about anyone's account."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.normalise(typed)
        if key is None:
            return Response({"email": gmail.NOT_GMAIL},
                            status=status.HTTP_400_BAD_REQUEST)
        ip = client_ip(request)
        try:
            signup_cleanup.prune_if_due()
            if not signup_limit.ip_is_throttled(ip):
                # Charged whatever happens behind it: counting only the mails
                # that went out would let a caller read from their own inbox
                # how fast the budget ran out, and so whether an address is taken.
                signup_limit.register_attempt(ip)
                if (not signup_limit.queue_is_full()
                        and not User.objects.filter(email_key=key).exists()):
                    # Mailed to the address as typed, which Gmail delivers to
                    # the same inbox as the normalised one; the account keeps
                    # the typed form.
                    email_codes.issue(typed.strip().lower(), key, EmailCode.SIGNUP)
        except DatabaseError:
            # Answered as ever: a 500 would tell a stranger something.
            logger.exception("Could not start a sign-up")
        return Response({"detail": SIGNUP_SENT}, status=status.HTTP_202_ACCEPTED)


class SignupConfirmView(generics.GenericAPIView):
    """Prove the address with the mailed code and create the account.

    The account is created in the SETUP state: no role, no password, nothing
    reachable. One refusal sentence for every failure."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.normalise(typed)
        ip = client_ip(request)
        refused = Response({"detail": email_codes.REFUSAL},
                           status=status.HTTP_400_BAD_REQUEST)
        if key is None or signup_limit.confirm_is_throttled(ip):
            return refused
        try:
            if not email_codes.check(key, EmailCode.SIGNUP, _posted(request, "code")):
                signup_limit.register_confirm_failure(ip)
                return refused
            address = typed.strip().lower()
            with transaction.atomic():
                if User.objects.filter(email_key=key).exists():
                    return refused
                user = User(email=address, username=address, status=User.SETUP,
                            role=None, email_verified=True, self_signup=True)
                user.set_unusable_password()
                user.save()
        except (DatabaseError, IntegrityError):
            logger.exception("Could not create a sign-up account")
            return refused
        log_activity(None, ActivityLog.CREATED, ActivityLog.SECURITY,
                     entity_type="User", entity_id=user.pk,
                     entity_label=f"{user.email} - signed up",
                     kind=ActivityLog.KIND_SELF_SIGNUP)
        return Response({"detail": SIGNUP_DONE, "state": "created"},
                        status=status.HTTP_201_CREATED)


class CodeRequestView(generics.GenericAPIView):
    """Ask for a sign-in code. Always 202 with the same sentence: an address
    with no account, an administrator's, an archived one and a locked one are
    all answered alike and nothing is mailed to them."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.email_key(typed) if isinstance(typed, str) else None
        ip = client_ip(request)
        try:
            signup_cleanup.prune_if_due()
            if not signup_limit.resend_is_throttled(ip):
                signup_limit.register_resend(ip)
                locked, _retry = is_locked(key or "", ip)
                user = None if locked else _signin_user(key)
                if user is not None:
                    email_codes.issue(user.email, key, EmailCode.SIGNIN)
        except DatabaseError:
            logger.exception("Could not send a sign-in code")
        return Response({"detail": CODE_SENT}, status=status.HTTP_202_ACCEPTED)


class CodeVerifyView(generics.GenericAPIView):
    """Sign in with the mailed code. A set-up account gets a ticket and no
    token; an active one gets the same tokens a password sign-in gives."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def post(self, request):
        typed = _posted(request, "email")
        key = gmail.email_key(typed) if isinstance(typed, str) else None
        ip = client_ip(request)
        # The lock is keyed by the normalised address, so a dotted spelling
        # cannot walk round it.
        lock_name = key or ""
        locked, retry_after = is_locked(lock_name, ip)
        if locked:
            return Response({"detail": locked_message(retry_after)},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        refused = Response({"detail": email_codes.REFUSAL},
                           status=status.HTTP_400_BAD_REQUEST)
        if signup_limit.confirm_is_throttled(ip):
            return refused
        try:
            user = _signin_user(key)
            ok = email_codes.check(key, EmailCode.SIGNIN, _posted(request, "code"))
        except DatabaseError:
            logger.exception("Could not check a sign-in code")
            return refused
        if not ok or user is None:
            register_sign_in_failure(lock_name, ip)
            signup_limit.register_confirm_failure(ip)
            return refused

        clear_failures(lock_name, ip)
        if user.status == User.SETUP:
            return Response({"state": "setup_required",
                             "setup_ticket": _sign_ticket(user),
                             "email": user.email},
                            status=status.HTTP_200_OK)
        update_last_login(None, user)
        data = _session_for(user)
        log_activity(user, ActivityLog.LOGIN, ActivityLog.SECURITY)
        return Response(data, status=status.HTTP_200_OK)


class SetupView(generics.GenericAPIView):
    """Finish a new account: choose the role and give the details, and be let
    in. Takes the ticket the code sign-in handed out."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    @staticmethod
    def _clean(data):
        """Validate the body; returns (values, errors)."""
        errors, values = {}, {}

        role = data.get("role")
        if role not in SETUP_ROLES:
            errors["role"] = "Choose Social Worker or Psychologist."
        values["role"] = role

        for field, label in (("first_name", "first name"), ("last_name", "last name")):
            raw = data.get(field)
            text = raw.strip() if isinstance(raw, str) else ""
            if not text:
                errors[field] = f"Enter your {label}."
            elif len(text) > 150:
                errors[field] = f"Your {label} is too long."
            else:
                try:
                    values[field] = refuse_unreadable(text)
                except serializers.ValidationError as exc:
                    errors[field] = str(exc.detail[0])
        middle = data.get("middle_name", data.get("middle_initial"))
        middle = middle.strip() if isinstance(middle, str) else ""
        if middle:
            try:
                refuse_unreadable(middle)
            except serializers.ValidationError as exc:
                errors["middle_name"] = str(exc.detail[0])
            else:
                # The account keeps an initial (middle_initial is five
                # characters wide, and the display name uses an initial).
                values["middle_initial"] = f"{middle[0].upper()}."
        else:
            values["middle_initial"] = ""

        phone = data.get("phone")
        try:
            values["phone"] = normalise_ph_mobile(phone if isinstance(phone, str) else "")
        except InvalidPhilippineMobile as exc:
            errors["phone"] = str(exc)

        number = data.get("license_number")
        number = number.strip() if isinstance(number, str) else ""
        until_raw = data.get("license_valid_until")
        until = None
        if isinstance(until_raw, str) and until_raw.strip():
            try:
                until = date.fromisoformat(until_raw.strip())
            except ValueError:
                errors["license_valid_until"] = "Enter the date as YYYY-MM-DD."
        if len(number) > 50:
            errors["license_number"] = "That licence number is too long."
        if role == Role.PSYCHOLOGIST:
            if not number:
                errors.setdefault("license_number",
                                  "Enter your PRC licence number.")
            if until is None:
                errors.setdefault("license_valid_until",
                                  "Enter the date your licence is valid until.")
            elif until < timezone.localdate():
                errors["license_valid_until"] = "That licence has already expired."
        values["license_number"], values["license_valid_until"] = number, until
        return values, errors

    def post(self, request):
        data = request.data if hasattr(request.data, "get") else {}
        user = _read_ticket(data.get("setup_ticket"))
        if user is None:
            return Response({"detail": SETUP_EXPIRED},
                            status=status.HTTP_400_BAD_REQUEST)
        values, errors = self._clean(data)
        if ("license_number" not in errors
                and licence.held_by_another(values["license_number"], user)):
            errors["license_number"] = licence.ALREADY_HELD
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # Locked and read again: two submissions of one ticket, or a
            # submission racing the ISA archiving the account, finish once.
            user = (User.objects.select_for_update().select_related("role")
                    .filter(pk=user.pk, status=User.SETUP).first())
            if user is None:
                return Response({"detail": SETUP_EXPIRED},
                                status=status.HTTP_400_BAD_REQUEST)
            user.role, _ = Role.objects.get_or_create(role_name=values["role"])
            user.first_name = values["first_name"]
            user.last_name = values["last_name"]
            user.middle_initial = values["middle_initial"]
            if values["phone"]:
                user.phone, user.phone_verified = values["phone"], False
            user.status = User.ACTIVE
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.license_number = values["license_number"]
            profile.license_valid_until = values["license_valid_until"]
            profile.save()

        update_last_login(None, user)
        out = _session_for(user)
        log_activity(user, ActivityLog.CREATED, ActivityLog.SECURITY,
                     entity_type="User", entity_id=user.pk,
                     entity_label=(f"{user.fullname or user.email} - finished "
                                   f"setting up as {values['role']}"),
                     kind=ActivityLog.KIND_SELF_SIGNUP)
        log_activity(user, ActivityLog.LOGIN, ActivityLog.SECURITY)
        return Response(out, status=status.HTTP_200_OK)
