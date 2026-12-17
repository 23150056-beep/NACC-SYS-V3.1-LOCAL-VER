"""Google Sign-In and sign-up for staff and psychologists.

The flow: the browser gets an ID token from Google, POSTs it here, and this
module decides what that address is entitled to. One button does both jobs —
first use registers, later uses sign in.

This door only signs in. Since 16 Dec 2026 it never creates an account: new
people sign up with Gmail and a mailed code (accounts/code_views.py), so an
address that matches no account, or one that still sits in the old PENDING
status, is told to do that.

Two refusals are absolute and predate the sign-up flow:

* Administrators authenticate with a password, never through Google. The admin
  account is the agency's recovery path, and tying it to a third-party identity
  provider means an outage there locks RACCO I out of its own records.
* An archived address cannot re-register itself. Deactivation would otherwise
  be undone by the deactivated person.
"""

import logging

from django.conf import settings
from django.utils import timezone
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework.exceptions import AuthenticationFailed

from accounts import capabilities
from accounts.models import Role, User

logger = logging.getLogger(__name__)

# Google signs its ID tokens under one of these two issuer strings.
_VALID_ISSUERS = ("accounts.google.com", "https://accounts.google.com")

# Deliberately vague, and identical for "no such account", "wrong role" and
# "archived". A precise message here would let anyone with a Google account
# probe which addresses belong to agency staff.
_GENERIC_DENIAL = (
    "This Google account is not authorised for the system. Ask an "
    "Administrator to create your account first, or sign in with your "
    "email and password."
)


# Two lists decide this door, and they answer different questions:
#
# * capabilities.CLAIMABLE_AT_SIGNUP - what a stranger may ASK FOR. It is read
#   where a new or pending request records its requested role: a claim, never
#   a grant, and the same list the typed sign-up form reads.
# * capabilities.SIGNS_IN_WITH_GOOGLE - who may SIGN IN here once approved
#   (resolve_google_user's last check). It may hold a role nobody may claim:
#   an account promoted to it may be Google-only, with no password to fall
#   back on, and must still get in.
#
# Administrator is in neither, deliberately: that account is created by an
# existing administrator and never through this door.


class GoogleAuthUnavailable(AuthenticationFailed):
    """Raised when Google Sign-In is not configured on this server."""


class NoAccountForGoogle(AuthenticationFailed):
    """The address matches no account that can be signed in.

    Answered 403 by the view (Google authenticated them fine; this system has
    no account for them), so the login page can send them to the sign-up page.
    Safe to say: reaching this needs control of that Google account, so a
    caller learns nothing about anyone but themselves.
    """


NO_ACCOUNT = ("No account uses this Google address. Sign up with Gmail on "
              "the sign-up page.")


def verify_google_credential(credential):
    """Validate a Google ID token and return its claims.

    google-auth checks the signature against Google's rotating public keys and
    verifies audience and expiry. Anything it rejects, we reject.
    """
    client_id = settings.GOOGLE_OAUTH_CLIENT_ID
    if not client_id:
        raise GoogleAuthUnavailable(
            "Google Sign-In is not configured on this server.")
    if not credential:
        raise AuthenticationFailed("Missing Google credential.")

    try:
        claims = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
            # Small tolerance for clock drift between Google and this
            # container; without it a correct token can fail near its edges.
            clock_skew_in_seconds=10,
        )
    except ValueError as exc:
        # Covers a bad signature, the wrong audience, an expired token and
        # malformed input alike — none of which the caller should be able to
        # tell apart.
        logger.warning("Rejected Google credential: %s", exc)
        raise AuthenticationFailed("Google sign-in failed. Please try again.") from exc

    if claims.get("iss") not in _VALID_ISSUERS:
        raise AuthenticationFailed("Google sign-in failed. Please try again.")

    # An unverified address proves only that someone typed it into a Google
    # account, so it must never be matched against an agency account.
    if not claims.get("email_verified"):
        raise AuthenticationFailed(
            "Your Google account's email address is not verified.")

    if not claims.get("email"):
        raise AuthenticationFailed("Google did not return an email address.")

    allowed_domains = settings.GOOGLE_ALLOWED_DOMAINS
    if allowed_domains:
        domain = claims["email"].rsplit("@", 1)[-1].lower()
        if domain not in allowed_domains:
            raise AuthenticationFailed(
                "Only agency Google accounts may sign in this way.")

    return claims


def resolve_google_user(claims, requested_role_name=None, ip=None):
    """Map verified Google claims onto an existing User.

    Returns an ACTIVE, eligible User, or raises: NoAccountForGoogle when the
    address matches no account (or only an old, never-approved request),
    AuthenticationFailed for anything refused outright. `requested_role_name`
    and `ip` are accepted and ignored: nothing is created here any more.
    """
    sub = claims["sub"]
    email = claims["email"].strip().lower()

    # Prefer the stable subject id; fall back to email only for the first
    # sign-in of an account that has nothing linked yet.
    user = User.objects.filter(google_sub=sub).first()
    if user is None:
        user = User.objects.filter(email__iexact=email, google_sub__isnull=True).first()

    if user is None:
        # An email already in use but linked to a *different* Google subject is
        # someone arriving at an address that is already spoken for.
        if User.objects.filter(email__iexact=email).exists():
            raise AuthenticationFailed(_GENERIC_DENIAL)
        raise NoAccountForGoogle(NO_ACCOUNT)

    role_name = user.role.role_name if user.role else None

    # Administrators are excluded on purpose: the admin account is the
    # system's recovery path, and tying it to a third-party identity provider
    # means an outage or a lost Google account locks the agency out of its own
    # records. Admins keep password login.
    if role_name == Role.ADMINISTRATOR:
        raise AuthenticationFailed(
            "Administrator accounts sign in with email and password, not Google.")

    # Archived first, and generic: a deactivated person must not be able to tell
    # their account still exists.
    if user.status == User.ARCHIVED:
        raise AuthenticationFailed(_GENERIC_DENIAL)

    if user.status == User.PENDING:
        raise NoAccountForGoogle(NO_ACCOUNT)

    if role_name not in capabilities.SIGNS_IN_WITH_GOOGLE:
        raise AuthenticationFailed(_GENERIC_DENIAL)

    if user.status != User.ACTIVE or not user.is_active:
        raise AuthenticationFailed(_GENERIC_DENIAL)

    return user


def link_google_account(user, claims):
    """Record the Google link on first use and return whether it was new."""
    updates = []
    newly_linked = False

    if not user.google_sub:
        user.google_sub = claims["sub"]
        updates.append("google_sub")
        newly_linked = True

    # A Google user has no password to rotate, so leaving this flag set would
    # trap them in the change-password gate with nothing to change. An account
    # that still holds a live temporary password keeps it: signing in with
    # Google must not waive the change the administrator required of it.
    if user.must_change_password and not user.has_usable_password():
        user.must_change_password = False
        updates.append("must_change_password")

    user.last_login = timezone.now()
    updates.append("last_login")

    if updates:
        updates.append("updated_at")
        user.save(update_fields=updates)

    return newly_linked
