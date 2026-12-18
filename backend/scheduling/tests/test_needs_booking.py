"""GET /api/schedule/needs-booking/ - who the Calendar's "Needs booking" tab
lists, and that it is the care-gap rule and not a second copy of it. The clock
is pinned (Monday 19 Oct 2026, 10:00 in Manila)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from accounts.models import Role
from children.models import Child
from clinical.models import CaseReferral
from scheduling.models import Appointment

User = get_user_model()
NOW = datetime(2026, 10, 19, 2, 0, tzinfo=dt_timezone.utc)
URL = "/api/schedule/needs-booking/"
BOOKING = {"no_upcoming_appointment", "follow_up_overdue"}


class NeedsBookingBase(APITestCase):
    def setUp(self):
        clock = patch("django.utils.timezone.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        roles = {r: Role.objects.get_or_create(role_name=r)[0] for r in
                 (Role.STAFF, Role.PSYCHOLOGIST, Role.ADMINISTRATOR, Role.OFFICER)}
        make = lambda tag, role, **kw: User.objects.create_user(  # noqa: E731
            email=f"{tag}@t.ph", username=f"{tag}@t.ph", password="pass12345",
            role=roles[role], **kw)
        self.sw = make("sw", Role.STAFF, first_name="Editha", last_name="Pascua")
        self.other_sw = make("sw2", Role.STAFF)
        self.officer = make("officer", Role.OFFICER)
        self.admin = make("admin", Role.ADMINISTRATOR)
        self.psy = make("psy", Role.PSYCHOLOGIST, first_name="Marivic", last_name="Bulan")
        self.n = 0

    def child(self, worker, *, referral=True, psy=True, **kw):
        self.n += 1
        c = Child.objects.create(
            first_name="Kid", last_name=str(self.n), fullname=f"Kid {self.n}",
            case_type="Adoption", social_worker=worker,
            assigned_psychologist=self.psy if psy else None, **kw)
        if referral:
            CaseReferral.objects.create(child=c, original_filename="r.pdf")
        return c

    def session(self, child, days, status=Appointment.SCHEDULED):
        return Appointment.objects.create(
            child=child, psychologist=self.psy, status=status,
            start=NOW + timedelta(days=days), duration_minutes=60)

    def get(self, user):
        client = APIClient()
        if user:
            client.force_authenticate(user)
        return client.get(URL)

    def ids(self, user):
        res = self.get(user)
        self.assertEqual(200, res.status_code, res.content[:200])
        return [r["child_id"] for r in res.data]


class AccessTest(NeedsBookingBase):
    def test_nobody_signed_in_is_401(self):
        self.assertEqual(401, self.get(None).status_code)

    def test_a_psychologist_is_403(self):
        self.assertEqual(403, self.get(self.psy).status_code)

    def test_a_social_worker_sees_only_their_own(self):
        mine = self.child(self.sw)
        self.child(self.other_sw)
        self.assertEqual([mine.id], self.ids(self.sw))

    def test_the_officer_and_the_isa_see_every_record(self):
        a, b, c = self.child(self.sw), self.child(self.other_sw), self.child(None)
        for who in (self.officer, self.admin):
            self.assertEqual({a.id, b.id, c.id}, set(self.ids(who)))

    def test_a_closed_record_is_not_listed(self):
        self.child(self.sw, status=Child.INACTIVE)
        self.assertEqual([], self.ids(self.sw))


class RowsTest(NeedsBookingBase):
    def test_only_the_two_booking_gaps_make_a_row(self):
        has_session = self.child(self.sw)
        self.session(has_session, 3)
        no_referral = self.child(self.sw, referral=False)     # also has no_case_referral
        self.assertEqual([no_referral.id], self.ids(self.sw))
        self.assertEqual([no_referral.id], self.ids(self.admin))

    def test_a_row_says_what_the_screen_needs(self):
        c = self.child(self.sw)
        self.session(c, -45, Appointment.COMPLETED)
        (row,) = self.get(self.sw).data
        self.assertEqual({
            "child_id": c.id, "child_name": c.fullname, "case_number": f"C-{c.id:04d}",
            "psychologist": {"id": self.psy.id, "name": self.psy.fullname},
            "has_referral": True, "last_completed": "2026-09-04", "overdue": True,
            "bookable": True}, dict(row))

    def test_bookable_needs_a_referral_and_a_psychologist(self):
        both = self.child(self.sw)
        no_ref = self.child(self.sw, referral=False)
        no_psy = self.child(self.sw, psy=False)
        rows = {r["child_id"]: r for r in self.get(self.admin).data}
        self.assertEqual((True, False, False),
                         tuple(rows[c.id]["bookable"] for c in (both, no_ref, no_psy)))
        self.assertIsNone(rows[no_psy.id]["psychologist"])
        self.assertFalse(rows[no_ref.id]["has_referral"])

    def test_a_completed_session_with_one_to_come_is_not_listed(self):
        c = self.child(self.sw)
        self.session(c, -90, Appointment.COMPLETED)
        self.session(c, 5)
        self.assertEqual([], self.ids(self.sw))

    def test_last_completed_is_the_latest_completed_one(self):
        c = self.child(self.sw)
        self.session(c, -100, Appointment.COMPLETED)
        self.session(c, -10, Appointment.COMPLETED)
        self.session(c, -5, Appointment.CANCELLED)
        (row,) = self.get(self.sw).data
        self.assertEqual("2026-10-09", row["last_completed"])
        self.assertFalse(row["overdue"])

    def test_order_bookable_then_overdue_then_never_seen_then_oldest(self):
        cannot = self.child(self.sw, referral=False)
        recent = self.child(self.sw)
        self.session(recent, -10, Appointment.COMPLETED)
        never = self.child(self.sw)
        old = self.child(self.sw)
        self.session(old, -200, Appointment.COMPLETED)
        older = self.child(self.sw)
        self.session(older, -300, Appointment.COMPLETED)
        for who in (self.sw, self.admin):
            self.assertEqual([older.id, old.id, never.id, recent.id, cannot.id],
                             self.ids(who))


class EquivalenceTest(NeedsBookingBase):
    """The endpoint's children are the Dashboard's booking gaps, whoever asks."""

    def test_same_children_as_the_dashboard_care_gaps(self):
        for worker in (self.sw, self.other_sw, None):
            self.child(worker)
            self.child(worker, referral=False)
            self.child(worker, psy=False)
            seen = self.child(worker)
            self.session(seen, -60, Appointment.COMPLETED)
            booked = self.child(worker)
            self.session(booked, 4)
        for who in (self.sw, self.officer, self.admin):
            client = APIClient()
            client.force_authenticate(who)
            dash = client.get("/api/reports/dashboard/")
            self.assertEqual(200, dash.status_code)
            expected = {g["child_id"] for g in dash.data["care_gaps"]
                        if g["type"] in BOOKING}
            self.assertTrue(expected)
            self.assertEqual(expected, set(self.ids(who)), who.email)
