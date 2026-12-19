"""GET /api/schedule/needs-booking/ - the Calendar's "Needs booking" list.

It restates no rule. The children are the asker's own visible ACTIVE records,
put through `clinical.care_gaps.alerts_for` (the same call the Dashboard, the
assistant and Records read) and kept to the two booking gaps. What this adds is
what the screen needs to act on a row: the child's case reference, their
psychologist, whether a case referral is on file, when they were last seen, and
`bookable` (a referral AND a psychologist - the two things a booking needs
before the calendar will take it). Whether a time is open is never asked here.

Order: bookable first, then overdue, then never seen, then the oldest last
session; the case number breaks ties.
"""
from django.db.models import Max
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.display import display_name
from accounts.permissions import KeepsRecords
from accounts.scoping import scope_to_visible
from children.models import Child
from clinical.care_gaps import alerts_for
from clinical.models import CaseReferral
from scheduling.models import Appointment
from scheduling.visibility import case_ref

BOOKING_GAPS = ("no_upcoming_appointment", "follow_up_overdue")


class NeedsBookingView(APIView):
    permission_classes = [IsAuthenticated, KeepsRecords]

    def get(self, request):
        # The carry-history rule does not apply to these rows, so the
        # pre-assessments are read plainly (compute_alerts reads them for the
        # ISA's set); everything is one read, whatever the number of rows.
        rows = list(scope_to_visible(Child.objects.all(), request, path=None)
                    .filter(status=Child.ACTIVE)
                    .select_related("assigned_psychologist")
                    .prefetch_related("pre_assessments"))
        gaps = [a for a in alerts_for(request, None, active_children=rows)
                if a["type"] in BOOKING_GAPS]
        overdue = {a["child_id"] for a in gaps if a["type"] == "follow_up_overdue"}
        wanted = {a["child_id"] for a in gaps}
        ids = list(wanted)
        by_id = {c.id: c for c in rows if c.id in wanted}
        has_referral = set(CaseReferral.objects.filter(child_id__in=ids)
                           .values_list("child_id", flat=True))
        last = dict(Appointment.objects
                    .filter(child_id__in=ids, status=Appointment.COMPLETED)
                    .values_list("child_id").annotate(last=Max("start")))
        out = []
        for cid in wanted:
            child = by_id[cid]
            psy = child.assigned_psychologist
            last_start = last.get(cid)
            referral = cid in has_referral
            out.append({
                "child_id": cid,
                "child_name": child.fullname,
                "case_number": case_ref(child),
                "psychologist": ({"id": psy.pk, "name": display_name(psy)}
                                 if psy else None),
                "has_referral": referral,
                "last_completed": (timezone.localtime(last_start).date().isoformat()
                                   if last_start else None),
                "overdue": cid in overdue,
                "bookable": bool(referral and psy),
            })
        out.sort(key=lambda r: (
            not r["bookable"], not r["overdue"], r["last_completed"] is not None,
            r["last_completed"] or "", r["case_number"]))
        return Response(out)
