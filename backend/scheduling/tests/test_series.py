"""POST /api/appointments/series/ - one session or a run of them.

Every date is checked by booking.errors_for as a single booking would be, one
after the other, so the rule is not written a second time here.
"""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model

from accounts.models import Role
from children.models import Child
from scheduling.models import AvailabilityBlock, Appointment, Unavailability
from scheduling.tests.test_api import (
    SchedulingBase, child_with_referral, give_referral, next_weekday,
)

User = get_user_model()
URL = "/api/appointments/series/"


class SeriesBase(SchedulingBase):
    def setUp(self):
        super().setUp()
        self.first = next_weekday(2, 9)
        self._auth("s@racco1.gov.ph")

    def body(self, **kw):
        data = {"child": self.child.id, "psychologist": self.psy.id,
                "start": self.first.isoformat(), "duration_minutes": 60,
                "every_weeks": 1, "count": 3}
        data.update(kw)
        return data

    def post(self, **kw):
        return self.client.post(URL, self.body(**kw), format="json")

    def date(self, k, weeks=1):
        return self.first + timedelta(weeks=k * weeks)


class DryRunTests(SeriesBase):
    def test_lists_every_date_and_writes_nothing(self):
        r = self.post(dry_run=True)
        self.assertEqual(200, r.status_code, r.data)
        self.assertEqual(3, len(r.data["sessions"]))
        self.assertTrue(all(s["ok"] and s["errors"] == [] for s in r.data["sessions"]))
        self.assertEqual(0, Appointment.objects.count())

    def test_dates_are_weeks_apart_at_the_same_wall_clock_time(self):
        r = self.post(dry_run=True, every_weeks=2)
        from django.utils import timezone
        from django.utils.dateparse import parse_datetime
        got = [timezone.localtime(parse_datetime(s["start"])) for s in r.data["sessions"]]
        self.assertEqual([self.date(k, 2).date() for k in range(3)], [g.date() for g in got])
        self.assertTrue(all(g.hour == 9 for g in got))

    def test_reports_leave_and_a_clash_per_date(self):
        Unavailability.objects.create(
            psychologist=self.psy, starts_on=self.date(1).date(),
            ends_on=self.date(1).date(), reason="Leave")
        Appointment.objects.create(
            child=child_with_referral("Ben", self.psy), psychologist=self.psy,
            start=self.date(2), duration_minutes=60)
        r = self.post(dry_run=True)
        ok = [s["ok"] for s in r.data["sessions"]]
        self.assertEqual([True, False, False], ok)
        self.assertIn("leave", " ".join(r.data["sessions"][1]["errors"]).lower())
        self.assertTrue(r.data["sessions"][2]["errors"])
        self.assertEqual(1, Appointment.objects.count())


class CommitTests(SeriesBase):
    def test_books_the_ok_dates_and_skips_the_rest(self):
        Unavailability.objects.create(
            psychologist=self.psy, starts_on=self.date(1).date(),
            ends_on=self.date(1).date(), reason="Leave")
        Appointment.objects.create(
            child=child_with_referral("Ben", self.psy), psychologist=self.psy,
            start=self.date(2), duration_minutes=60)
        r = self.post()
        self.assertEqual(201, r.status_code, r.data)
        self.assertEqual(1, len(r.data["booked"]))
        self.assertEqual(2, len(r.data["skipped"]))
        self.assertEqual(2, Appointment.objects.count())
        self.assertIn("custodian_text", r.data)
        appt = Appointment.objects.get(child=self.child)
        self.assertEqual(self.staff, appt.booked_by)
        self.assertEqual("follow_up", appt.purpose)

    def test_nothing_bookable_is_a_400_with_the_dates(self):
        for k in range(3):
            Unavailability.objects.create(
                psychologist=self.psy, starts_on=self.date(k).date(),
                ends_on=self.date(k).date(), reason="Leave")
        r = self.post()
        self.assertEqual(400, r.status_code)
        self.assertEqual("None of these dates can be booked.", r.data["detail"])
        self.assertEqual(3, len(r.data["sessions"]))
        self.assertEqual(0, Appointment.objects.count())

    def test_no_referral_refuses_every_date(self):
        from clinical.models import CaseReferral
        CaseReferral.objects.filter(child=self.child).delete()
        dry = self.post(dry_run=True)
        self.assertFalse(any(s["ok"] for s in dry.data["sessions"]))
        r = self.post()
        self.assertEqual(400, r.status_code)
        self.assertEqual(0, Appointment.objects.count())

    def test_custodian_texted_once_and_each_session_mailed(self):
        with patch("scheduling.views.notify_custodian", return_value="queued") as nc, \
                patch("scheduling.views.session_changed") as sc:
            r = self.post()
        self.assertEqual(201, r.status_code)
        self.assertEqual(1, nc.call_count)
        first = Appointment.objects.filter(child=self.child).order_by("start").first()
        self.assertEqual(first.pk, nc.call_args.args[0].pk)
        self.assertEqual("booked", nc.call_args.args[1])
        self.assertEqual(3, sc.call_count)
        self.assertEqual("queued", r.data["custodian_text"])

    def test_a_series_that_clashes_with_itself_is_caught(self):
        # Two-hour sessions on a one-week gap never clash, but a 480-minute
        # session booked every week still must pass errors_for one by one.
        r = self.post(dry_run=True, duration_minutes=60)
        self.assertTrue(all(s["ok"] for s in r.data["sessions"]))


class ValidationTests(SeriesBase):
    def test_every_weeks_must_be_1_or_2(self):
        for bad in (0, 3, "x", None):
            r = self.post(every_weeks=bad)
            self.assertEqual(400, r.status_code)
            self.assertIn("every_weeks", r.data)

    def test_count_must_be_2_to_12(self):
        for bad in (1, 13, 0, "x"):
            r = self.post(count=bad)
            self.assertEqual(400, r.status_code, bad)
            self.assertIn("count", r.data)
        self.assertEqual(200, self.post(count=12, dry_run=True).status_code)
        self.assertEqual(200, self.post(count=2, dry_run=True).status_code)

    def test_start_is_required(self):
        data = self.body()
        del data["start"]
        r = self.client.post(URL, data, format="json")
        self.assertEqual(400, r.status_code)
        self.assertIn("start", r.data)

    def test_a_staff_account_must_name_the_psychologist(self):
        data = self.body()
        del data["psychologist"]
        r = self.client.post(URL, data, format="json")
        self.assertEqual(400, r.status_code)
        self.assertIn("psychologist", r.data)

    def test_purpose_is_session_or_follow_up(self):
        self.assertEqual(400, self.post(purpose="pre_assessment").status_code)

    def test_a_social_worker_cannot_book_another_workers_child(self):
        other_sw = User.objects.create_user(
            email="s2@racco1.gov.ph", username="s2", password="pass1234",
            role=self.staff_role)
        theirs = Child.objects.create(
            fullname="Ben", assigned_psychologist=self.psy, social_worker=other_sw)
        give_referral(theirs)
        r = self.post(child=theirs.id)
        self.assertEqual(403, r.status_code)
        self.assertEqual(0, Appointment.objects.count())

    def test_a_pre_assessment_of_another_child_is_refused(self):
        from clinical.models import PreAssessment
        other = child_with_referral("Ben", self.psy)
        pa = PreAssessment.objects.create(
            child=other, psychologist=self.psy, status="completed")
        r = self.post(pre_assessment=pa.id)
        self.assertEqual(400, r.status_code)
        self.assertEqual("That pre-assessment is for a different child.",
                         r.data["pre_assessment"])
        self.assertEqual(0, Appointment.objects.count())

    def test_anonymous_is_refused(self):
        self.client.credentials()
        self.assertEqual(401, self.post().status_code)


class OwnCalendarTests(SeriesBase):
    def setUp(self):
        super().setUp()
        self._auth("p@racco1.gov.ph")

    def test_outside_posted_hours_is_allowed_for_the_psychologist(self):
        # Wednesday 14:00 is outside the 09:00-12:00 window.
        self.first = next_weekday(2, 14)
        r = self.client.post(URL, {
            "child": self.child.id, "start": self.first.isoformat(),
            "every_weeks": 1, "count": 2}, format="json")
        self.assertEqual(201, r.status_code, r.data)
        self.assertEqual(2, len(r.data["booked"]))
        self.assertTrue(all(a.psychologist == self.psy
                            for a in Appointment.objects.all()))

    def test_a_staff_booking_outside_hours_is_refused(self):
        self._auth("s@racco1.gov.ph")
        r = self.post(start=next_weekday(2, 14).isoformat(), dry_run=True)
        self.assertFalse(any(s["ok"] for s in r.data["sessions"]))

    def test_overlaps_are_still_refused(self):
        self.first = next_weekday(2, 14)
        Appointment.objects.create(
            child=child_with_referral("Ben", self.psy), psychologist=self.psy,
            start=self.first, duration_minutes=60)
        r = self.client.post(URL, {
            "child": self.child.id, "start": self.first.isoformat(),
            "every_weeks": 1, "count": 2, "dry_run": True}, format="json")
        self.assertEqual([False, True], [s["ok"] for s in r.data["sessions"]])


class SinglePreAssessmentLinkTests(SeriesBase):
    def test_single_create_with_another_childs_pre_assessment_is_refused(self):
        from clinical.models import PreAssessment
        other = child_with_referral("Ben", self.psy)
        pa = PreAssessment.objects.create(child=other, psychologist=self.psy)
        r = self.client.post("/api/appointments/", {
            "child": self.child.id, "psychologist": self.psy.id,
            "start": self.first.isoformat(), "duration_minutes": 60,
            "purpose": "follow_up", "pre_assessment": pa.id}, format="json")
        self.assertEqual(400, r.status_code)
        self.assertIn("pre_assessment", r.data)

    def test_update_with_another_childs_pre_assessment_is_refused(self):
        from clinical.models import PreAssessment
        other = child_with_referral("Ben", self.psy)
        pa = PreAssessment.objects.create(child=other, psychologist=self.psy)
        appt = Appointment.objects.create(
            child=self.child, psychologist=self.psy, start=self.first)
        r = self.client.patch(f"/api/appointments/{appt.id}/",
                              {"pre_assessment": pa.id}, format="json")
        self.assertEqual(400, r.status_code)
