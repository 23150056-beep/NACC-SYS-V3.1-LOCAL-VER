"""Which psychologists a social worker may ask to take a child.

A psychologist who signed up on their own (the open Gmail sign-up) can sign in
and work as soon as set-up is finished, but cannot be offered cases until the
ISA has verified them. Everything else that was ever a psychologist - added by
an administrator, approved from the old queue, or here before this existed
(migration 0022) - is offered as before.

There is no licence check any more (the PRC licence was removed from the
product on 17 Nov 2026): verification is the ISA's own say-so that this is a
real colleague.

One rule, written here, used by the picker (`PsychologistListView`) and by the
refusals in children/serializers.py and children/assignment.py. A picker and a
refusal that each wrote their own would drift, and the one that drifts is the
one that offers somebody the server then turns away.
"""
from django.db.models import Q

from accounts.models import Role, User

NOT_VERIFIED = "This psychologist has not been verified by the ISA yet."


def offerable_psychologists():
    """Active psychologists who may be asked to take a case."""
    return (User.objects
            .filter(role__role_name=Role.PSYCHOLOGIST, status=User.ACTIVE)
            .filter(Q(self_signup=False) | Q(profile__verified_at__isnull=False)))


def is_offerable_psychologist(user):
    """The same rule for one user already in hand."""
    if (user is None or not user.is_active
            or getattr(getattr(user, "role", None), "role_name", None) != Role.PSYCHOLOGIST):
        return False
    if not user.self_signup:
        return True
    return offerable_psychologists().filter(pk=user.pk).exists()


def verification_pending(user):
    """A self-signed-up psychologist whom the ISA has not verified."""
    return (user.self_signup and user.status == User.ACTIVE
            and getattr(getattr(user, "role", None), "role_name", None) == Role.PSYCHOLOGIST
            and not offerable_psychologists().filter(pk=user.pk).exists())
