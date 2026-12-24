"""Signing up and signing in with a code mailed to a Gmail address
(design note 2026-12-16-gmail-code-sign-in-design.md).

Five open endpoints, one idea: whoever can read the mail for an address may
make an account for it and sign in to it. What stops that being a free-for-all
is that the address must be a real Gmail one (the code goes to it), a person
reaches nothing until they have chosen a role and filled in their details, and
a psychologist is not offered cases until the ISA has verified them.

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

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core import signing
from django.db import DatabaseError, IntegrityError, transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response

from accounts import capabilities, email_codes, gmail, signup_cleanup, signup_limit
from accounts.lockout import client_ip, clear_failures, is_locked
from accounts.lockout_log import locked_message, register_sign_in_failure
from accounts.models import EmailCode, Role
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
CODE_SENT = ("If this address can use NACC SYS, a code is on its way. "
             "Check your inbox (and Spam).")
SETUP_EXPIRED = "This set-up link has expired. Sign in again to get a new code."

TICKET_SALT = "accounts.setup"
TICKET_MAX_AGE = 30 * 60

# After a code sign-in the person holds a second note: "this person just read a
# code from this inbox", good for making or changing a password and nothing else
# (accounts/password_views.py). Fifteen minutes, and dead once the password hash
# moves.
PASSWORD_TICKET_SALT = "accounts.password"
PASSWORD_TICKET_MAX_AGE = 15 * 60

# The note the forgot-password door hands out (accounts/reset_views.py). No
# session comes with it. Its own salt, so no other ticket is accepted there.
RESET_TICKET_SALT = "accounts.reset"
RESET_TICKET_MAX_AGE = 15 * 60

# Who a code can sign in: an account that exists and is not an administrator.
# The ISA keeps the password door, so a mail outage cannot lock out the one
# person who would fix it.
_CODE_STATUSES = (User.ACTIVE, User.SETUP)


def _posted(request, name):
    """One field of a body that anyone on the internet may have sent: a JSON
    list or a bare string has no .get(), and would otherwise be a 500. So would
    a string holding half a surrogate pair, which nothing downstream can
    encode, or a NUL, which PostgreSQL refuses; both read as missing."""
    data = request.data
    value = data.get(name) if hasattr(data, "get") else None
    if isinstance(value, str):
        if "\x00" in value:
            return None
        try:
            value.encode()
        except UnicodeEncodeError:
            return None
    return value


def _signin_user(key):
    """The account a sign-in code may be issued for, or None."""
    if not key:
        return None
    user = (User.objects.select_related("role").filter(email_key=key).first())
    if (user is None or user.status not in _CODE_STATUSES
            or (user.role_id and user.role.role_name == Role.ADMINISTRATOR)):
        return None
    return user


def _bound_to(salt, user):
    """What must still be true of the account for a note to be good."""
    bound = user.get_session_auth_hash()
    if salt == RESET_TICKET_SALT:
        # A reset was proved through one inbox; it dies if the address moves.
        bound = f"{bound}:{user.email_key}"
    return bound


def _sign(salt, user):
    """A note tied to the password hash: it dies the moment the hash moves."""
    return signing.TimestampSigner(salt=salt).sign(f"{user.pk}:{_bound_to(salt, user)}")


def _signed_for(salt, max_age, ticket, users):
    """The account among `users` a note was signed for, or None. Bad signature,
    old age, a changed password hash (or address, for a reset) and an account
    outside `users` all read the same."""
    if not isinstance(ticket, str) or not ticket:
        return None
    try:
        raw = signing.TimestampSigner(salt=salt).unsign(ticket, max_age=max_age)
        pk, _, claimed = raw.partition(":")
        user = users.filter(pk=int(pk)).first()
    except (signing.BadSignature, ValueError):
        return None
    if user is None or claimed != _bound_to(salt, user):
        return None
    return user


def _sign_ticket(user):
    return _sign(TICKET_SALT, user)


def _read_ticket(ticket):
    """The SETUP account a set-up ticket was issued for, or None."""
    return _signed_for(TICKET_SALT, TICKET_MAX_AGE, ticket,
                       User.objects.select_related("role").filter(status=User.SETUP))


def sign_password_ticket(user):
    return _sign(PASSWORD_TICKET_SALT, user)


def read_password_ticket(ticket):
    """The ACTIVE, non-administrator account a password ticket was issued for,
    or None."""
    user = _signed_for(PASSWORD_TICKET_SALT, PASSWORD_TICKET_MAX_AGE, ticket,
                       User.objects.select_related("role").filter(status=User.ACTIVE))
    if user is None or not user.role_id or user.role.role_name == Role.ADMINISTRATOR:
        return None
    return user


def can_reset(user):
    """Whether a forgotten password may be reset by mailed code: any working
    account, the Administrator's included (owner, 24 Dec 2026)."""
    return bool(user is not None and user.status == User.ACTIVE and user.role_id
                and user.role.role_name in capabilities.EVERY_ROLE)


def sign_reset_ticket(user):
    return _sign(RESET_TICKET_SALT, user)


def read_reset_ticket(ticket, lock=False):
    """The account a reset ticket was issued for, or None. `lock` holds its row
    (inside a transaction), so the checks are made on what will be written."""
    users = User.objects.select_related("role")
    if lock:
        # of=self: PostgreSQL refuses to lock the nullable side of the role join.
        users = users.select_for_update(of=("self",))
    user = _signed_for(RESET_TICKET_SALT, RESET_TICKET_MAX_AGE, ticket, users)
    return user if can_reset(user) else None


def _session_for(user):
    """{refresh, access, user} exactly as LoginView returns it: the token comes
    from LoginSerializer.get_token, so the role claim and the `pwd` binding are
    the same whichever door minted it."""
    refresh = LoginSerializer.get_token(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token),
            "user": UserSerializer(user).data}


def _create_setup_account(typed, key):
    """Create the SETUP account for a proved Gmail address, or return None when
    an account already uses the key (or the insert loses a race). The one place
    a self sign-up is made, for signup/confirm/ and the one-door code verify."""
    address = typed.strip().lower()
    try:
        with transaction.atomic():
            if User.objects.filter(email_key=key).exists():
                return None
            user = User(email=address, username=address, status=User.SETUP,
                        role=None, email_verified=True, self_signup=True)
            user.set_unusable_password()
            user.save()
    except (DatabaseError, IntegrityError):
        logger.exception("Could not create a sign-up account")
        return None
    log_activity(None, ActivityLog.CREATED, ActivityLog.SECURITY,
                 entity_type="User", entity_id=user.pk,
                 entity_label=f"{user.email} - signed up",
                 kind=ActivityLog.KIND_SELF_SIGNUP)
    return user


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
            if signup_limit.ip_is_throttled(ip):
                logger.info("Sign-up for %s not mailed: too many sign-ups from this IP", key)
            else:
                # Charged whatever happens behind it: counting only the mails
                # that went out would let a caller read from their own inbox
                # how fast the budget ran out, and so whether an address is taken.
                signup_limit.register_attempt(ip)
                if signup_limit.queue_is_full():
                    logger.info("Sign-up for %s not mailed: the sign-up queue is full", key)
                elif User.objects.filter(email_key=key).exists():
                    logger.info("Sign-up for %s not mailed: an account already "
                                "uses this address", key)
                else:
                    # Mailed to the address as typed, which Gmail delivers to
                    # the same inbox as the normalised one; the account keeps
                    # the typed form.
                    email_codes.issue(typed.strip().lower(), key, EmailCode.SIGNUP,
                                      background=True)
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
        except DatabaseError:
            logger.exception("Could not check a sign-up code")
            return refused
        if _create_setup_account(typed, key) is None:
            return refused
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
            if signup_limit.resend_is_throttled(ip):
                logger.info("Sign-in code for %s not mailed: too many requests from this IP",
                            key)
            else:
                signup_limit.register_resend(ip)
                locked, _retry = is_locked(key or "", ip)
                user = None if locked else _signin_user(key)
                if user is not None:
                    email_codes.issue(user.email, key, EmailCode.SIGNIN, background=True)
                elif locked:
                    logger.info("Sign-in code for %s not mailed: sign-in is locked", key)
                elif key and User.objects.filter(email_key=key).exists():
                    logger.info("Sign-in code for %s not mailed: an account uses this "
                                "address but cannot sign in by code (administrator, "
                                "archived or pending)", key)
                elif gmail.normalise(typed) is None:
                    logger.info("Sign-in code for %s not mailed: no account and not "
                                "a Gmail address", key)
                elif signup_limit.queue_is_full():
                    logger.info("Sign-in code for %s not mailed: the sign-up queue "
                                "is full", key)
                else:
                    # A new address: the same page signs it up. Not charged to
                    # the sign-up budget (register_attempt), see the design note.
                    email_codes.issue(typed.strip().lower(), key, EmailCode.SIGNUP,
                                      background=True)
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
        submitted = _posted(request, "code")
        new_address = False
        try:
            user = _signin_user(key)
            if (user is None and key and gmail.normalise(typed) is not None
                    and not User.objects.filter(email_key=key).exists()):
                # No account at all: the code may be a sign-up code.
                new_address = True
                ok = email_codes.check(key, EmailCode.SIGNUP, submitted)
            else:
                ok = email_codes.check(key, EmailCode.SIGNIN, submitted)
        except DatabaseError:
            logger.exception("Could not check a sign-in code")
            return refused
        if new_address and ok:
            user = _create_setup_account(typed, key)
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
        if user.role_id and user.role.role_name != Role.ADMINISTRATOR:
            data["password_ticket"] = sign_password_ticket(user)
        log_activity(user, ActivityLog.LOGIN, ActivityLog.SECURITY)
        return Response(data, status=status.HTTP_200_OK)


def _tell_the_isa(user):
    """Email the ISA that `user` finished setting up. A mail failure must never
    fail set-up, whatever it is."""
    try:
        from accounts import email_notifications
        email_notifications.new_signup(user, by=user)
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not tell the ISA about a new account")


class SetupView(generics.GenericAPIView):
    """Finish a new account: choose the role and give the details, and be let
    in. Takes the ticket the code sign-in handed out."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    @staticmethod
    def _clean(request):
        """Validate the body; returns (values, errors)."""
        errors, values, data = {}, {}, {}
        for name in ("role", "first_name", "last_name", "middle_name", "middle_initial",
                     "phone", "password", "password_confirm"):
            data[name] = _posted(request, name)
            # Text that reads as missing only because it cannot be encoded is
            # refused, or an optional field would be dropped in silence.
            if data[name] is None and isinstance(request.data.get(name), str):
                errors[name] = "This has a character that cannot be read."

        role = data.get("role")
        # What a new person may choose for themselves is what anybody may claim:
        # the Administrator and the RACC Officer are given by the ISA, never
        # chosen here. Read at the moment of use, so a test can widen the list.
        if role not in capabilities.CLAIMABLE_AT_SIGNUP:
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
        middle = data["middle_name"] or data["middle_initial"]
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

        # An optional password, made now so the person need not use a code next
        # time. Both blank means code only. Its strength is judged later, once
        # the account holds the names the similarity rule compares against.
        password, confirm = data.get("password"), data.get("password_confirm")
        if (password not in (None, "") or confirm not in (None, "")):
            if not isinstance(password, str) or not isinstance(confirm, str):
                errors["password"] = ["Enter a password."]
            elif password != confirm:
                errors["password"] = ["The two passwords do not match."]
            else:
                values["password"] = password

        return values, errors

    def post(self, request):
        user = _read_ticket(_posted(request, "setup_ticket"))
        if user is None:
            return Response({"detail": SETUP_EXPIRED},
                            status=status.HTTP_400_BAD_REQUEST)
        values, errors = self._clean(request)
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # Locked and read again: two submissions of one ticket, or a
            # submission racing the ISA archiving the account, finish once.
            # No select_related("role"): a SETUP account has no role, and
            # PostgreSQL refuses FOR UPDATE on the nullable side of the outer
            # join that would add (SQLite ignores the lock, so only a run on
            # PostgreSQL shows it).
            user = (User.objects.select_for_update()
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
            if "password" in values:
                try:
                    validate_password(values["password"], user)
                except DjangoValidationError as exc:
                    return Response({"password": list(exc.messages)},
                                    status=status.HTTP_400_BAD_REQUEST)
                # Before the session is minted: `pwd` follows the hash.
                user.set_password(values["password"])
            user.save()

        update_last_login(None, user)
        out = _session_for(user)
        _tell_the_isa(user)
        log_activity(user, ActivityLog.CREATED, ActivityLog.SECURITY,
                     entity_type="User", entity_id=user.pk,
                     entity_label=(f"{user.fullname or user.email} - finished "
                                   f"setting up as {values['role']}"),
                     kind=ActivityLog.KIND_SELF_SIGNUP)
        log_activity(user, ActivityLog.LOGIN, ActivityLog.SECURITY)
        return Response(out, status=status.HTTP_200_OK)
