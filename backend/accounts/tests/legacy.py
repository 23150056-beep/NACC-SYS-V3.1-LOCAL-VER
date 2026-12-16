"""A typed access request made without the closed sign-up form.

`auth/signup/` answers 410 now, but requests made before it closed are still in
the queue and the code that handles them (the confirm step, approval, the
console) is still live. This builds one the way the form did, so those tests
exercise the real queue rows rather than a hand-made look-alike.
"""
from types import SimpleNamespace

from accounts import email_verification, signup_limit
from accounts.serializers import SignupSerializer
from activity.models import ActivityLog
from activity.services import log_activity


def request_access(**fields):
    body = {"first_name": "Maria", "last_name": "Santos", "email": "maria@gmail.com",
            "password": "a-long-enough-passphrase-9", "requested_role": "Staff"}
    body.update(fields)
    serializer = SignupSerializer(data=body)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    email_verification.start(user)
    log_activity(None, ActivityLog.CREATED, ActivityLog.SECURITY, entity_type="User",
                 entity_label=(f"{user.fullname or user.email} — access request "
                               f"(asked for: "
                               f"{user.requested_role.role_name if user.requested_role else 'none stated'})"))
    return user


def signup_like_the_form(email, ip="127.0.0.1", **fields):
    """`request_access` plus what the form also did: charge the per-IP budget.
    Answers an object with `status_code` 202, as the form did."""
    request_access(email=email, first_name="Ana", last_name="Lopez",
                   password="Str0ngPass!2026", **fields)
    signup_limit.register_attempt(ip)
    return SimpleNamespace(status_code=202)
