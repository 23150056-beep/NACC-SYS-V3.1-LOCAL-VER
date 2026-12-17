"""The RACC Officer's casework desk, and the list of social workers.

Two doors, both explicitly routed (accounts/urls.py) so the deploy probe can
tell them from a 404:

* GET /api/social-workers/ - who may hold a record, for every screen that picks
  or filters by one. The ISA's and the Officer's screens read this and not
  the user directory (`/users/`, which is IT's and stays administrator-only),
  so the two cannot be shown different lists.
* GET /api/casework/overview/ - the four queues about records and the
  workload, for `capabilities.OVERSEES_CASEWORK`. Everything the ISA's console
  carries that is IT's - people and sign-ins, health, the version, the
  security log, the queues about accounts - is not built here at all: the
  view calls the queue functions by KEY and never by group, and the functions
  take `casework=True`, which names people through `entered_name` and never
  falls back to an email address. accounts/tests/test_casework_overview.py
  plants a sentinel in each IT field and searches the whole response.
"""
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import admin_overview as console
from accounts import capabilities
from accounts.models import User
from accounts.permissions import OverseesCasework, SeesEveryRecord
from children.models import Child

# The four queues about records, in the order the desk draws them. Picked by
# key: `names_to_fix` also says group "records" and is the ISA's (it names
# accounts and links to /users?edit=).
CASEWORK_NEED_KEYS = ("stuck_requests", "no_social_worker", "archived_holder", "duplicates")


class SocialWorkersView(APIView):
    """GET /api/social-workers/ - [{id, name, active, records, may_hold}].

    Staff accounts that are active, and any account that still holds an active
    record (a worker who was deactivated, or re-roled, with records left).
    `records` counts the active records held; `may_hold` says whether the
    account can be given more (a holder that cannot is listed so its records
    can be moved, never as a target). No email, no status beyond `active`."""
    permission_classes = [SeesEveryRecord]

    def get(self, request):
        users = (User.objects
                 .annotate(records=Count("social_work_records",
                                         filter=Q(social_work_records__status=Child.ACTIVE)))
                 .filter(Q(status=User.ACTIVE, role__role_name__in=capabilities.HOLDS_RECORDS)
                         | Q(records__gt=0))
                 .select_related("role")
                 .order_by("last_name", "first_name", "id"))
        return Response([
            {"id": u.pk, "name": console._named_person(u), "active": u.status == User.ACTIVE,
             "records": u.records,
             "may_hold": u.status == User.ACTIVE and capabilities.may_hold_records(u)}
            for u in users])


class CaseworkOverviewView(APIView):
    """GET /api/casework/overview/ - {generated_at, needs, workload}.

    Everything is read at one `now`, as the console's is."""
    permission_classes = [OverseesCasework]

    def get(self, request):
        now = timezone.now()
        tally = console._active_children_tally()
        built = {
            "stuck_requests": console._stuck_requests(now, casework=True),
            "no_social_worker": console._no_social_worker(now, tally, casework=True),
            "archived_holder": console._archived_holder(now, tally, casework=True),
            "duplicates": console._duplicates(now),
        }
        return Response({
            "generated_at": console._iso(now),
            "needs": [built[key] for key in CASEWORK_NEED_KEYS],
            "workload": console._workload(now, tally, casework=True),
        })
