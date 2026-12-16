"""Which psychologists a social worker may ask to take a child.

A psychologist who signed up on their own (the open Gmail sign-up) can sign in
and work as soon as set-up is finished, but cannot be offered cases until the
ISA has checked their PRC licence number. Everything else that was ever a
psychologist - added by an administrator, approved from the old queue, or here
before this existed (migration 0020) - is offered as before.

One rule, written here, used by the picker (`PsychologistListView`) and by the
refusals in children/serializers.py and children/assignment.py. A picker and a
refusal that each wrote their own would drift, and the one that drifts is the
one that offers somebody the server then turns away.
"""
from django.db.models import Q

from accounts.models import Role, User

NOT_CHECKED = "This psychologist's licence has not been checked yet."
ALREADY_HELD = ("That PRC licence number is already on another account. "
                "Ask the ISA if this is wrong.")


def _squash(number):
    """Case, spaces and dashes do not make a different licence."""
    return "".join(ch for ch in (number or "").casefold() if ch not in " -\t\u2010\u2011\u2012\u2013\u2014")


def held_by_another(number, user):
    """True when a different account's profile already holds this number.
    Blank is never held. Compared in Python: the table is one row per account
    and a SQL-side fold of spaces and dashes would differ by database."""
    wanted = _squash(number)
    if not wanted:
        return False
    from accounts.models import UserProfile
    others = (UserProfile.objects.exclude(user=user).exclude(license_number="")
              .values_list("license_number", flat=True))
    return any(_squash(n) == wanted for n in others)


def offerable_psychologists():
    """Active psychologists who may be asked to take a case."""
    return (User.objects
            .filter(role__role_name=Role.PSYCHOLOGIST, status=User.ACTIVE)
            .filter(Q(self_signup=False) | Q(profile__license_checked_at__isnull=False)))


def is_offerable_psychologist(user):
    """The same rule for one user already in hand."""
    if (user is None or not user.is_active
            or getattr(getattr(user, "role", None), "role_name", None) != Role.PSYCHOLOGIST):
        return False
    if not user.self_signup:
        return True
    return offerable_psychologists().filter(pk=user.pk).exists()


def licence_pending(user):
    """A self-signed-up psychologist whose licence nobody has checked."""
    return (user.self_signup and user.status == User.ACTIVE
            and getattr(getattr(user, "role", None), "role_name", None) == Role.PSYCHOLOGIST
            and not offerable_psychologists().filter(pk=user.pk).exists())
